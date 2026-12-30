"""Reuse a reviewed local sequence across two genuine browser engines."""
import copy
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import test_live as f
from backend import intelligence, selenium_bridge


class BridgeMarkers(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows file-sharing semantics")
    def test_locked_marker_retries_until_writer_handle_closes(self):
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                      wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory)/".boundary"
            marker.write_text("Previous 3", encoding="utf8")
            handle = kernel.CreateFileW(str(marker), 0x40000000, 0x4, None, 3, 0x80, None)
            self.assertNotEqual(handle, ctypes.c_void_p(-1).value)
            try:
                self.assertTrue(marker.exists())
                with self.assertRaises(PermissionError) as caught:
                    marker.read_text(encoding="utf8")
                self.assertEqual(caught.exception.errno, 13)
                print("Synthetic Windows sharing lock: exists=True, read_text errno=13")

                def release(_):
                    nonlocal handle
                    self.assertTrue(kernel.CloseHandle(handle))
                    handle = None
                    return False

                done = Mock()
                done.wait.side_effect = release
                self.assertEqual(selenium_bridge.read_marker(marker, threading.Event(), done), "Previous 3")
                done.wait.assert_called_once()
                marker.unlink()
                self.assertIsNone(selenium_bridge.read_marker(marker, threading.Event(), done))
                marker.write_text("Next 1", encoding="utf8")
                self.assertEqual(selenium_bridge.read_marker(marker, threading.Event(), done), "Next 1")
                print("Marker recovered after writer handle closed; next marker read unchanged")
            finally:
                if handle is not None:
                    kernel.CloseHandle(handle)

    def test_marker_removed_during_retry_is_not_processed(self):
        marker = Mock()
        marker.read_text.side_effect = [PermissionError(13, "Synthetic marker denial"), FileNotFoundError()]
        done = Mock()
        done.wait.return_value = False
        self.assertIsNone(selenium_bridge.read_marker(marker, threading.Event(), done))
        self.assertEqual(marker.read_text.call_count, 2)
        done.wait.assert_called_once()

    def test_persistent_permission_denial_is_not_ignored(self):
        marker = Mock()
        marker.read_text.side_effect = PermissionError(13, "Synthetic marker denial")
        done = Mock()
        done.wait.return_value = False
        with self.assertRaises(PermissionError):
            selenium_bridge.read_marker(marker, threading.Event(), done)
        self.assertEqual(marker.read_text.call_count, 10)
        self.assertEqual(done.wait.call_count, 9)

    def test_marker_retry_honors_cancel_and_completion(self):
        for cancelled in (True, False):
            with self.subTest(cancelled=cancelled):
                marker = Mock()
                marker.read_text.side_effect = PermissionError(13, "Synthetic marker denial")
                stop = threading.Event()
                if cancelled:
                    stop.set()
                done = Mock()
                done.wait.return_value = True
                self.assertIsNone(selenium_bridge.read_marker(marker, stop, done))
                self.assertEqual(marker.read_text.call_count, 1)
                self.assertEqual(done.wait.call_count, 0 if cancelled else 1)


class DualData(unittest.TestCase):
    setUp = f.Live.setUp
    call = f.Live.call
    run_stage = f.Live.run_stage
    approve = f.Live.approve

    def test_fill_replaces_existing_value_in_both_engines(self):
        case = dict(copy.deepcopy(f.CASES[1]), id="Replace", title="Replace an entered quantity")
        actions = [dict(selector="#quantity", operation="fill", value="1"),
                   dict(selector="#quantity", operation="fill", value="0"),
                   dict(selector="#check", operation="click", value="-"),
                   dict(selector="#result", operation="expect_text", value="Rejected")]
        for engine in ("python", "java"):
            with self.subTest(engine=engine):
                if engine == "java":
                    self.r = self.call("/api/runs", dict(prompt="Test replacing a quantity before checking zero",
                                       url=self.url, confirmed=True), 201)
                    self.base = "/api/runs/"+self.r["run_id"]+"/"
                    self.call("inputs", dict(engine=engine), method="PATCH")
                with patch.object(intelligence, "ask", side_effect=[f.STORY, dict(cases=[case, f.CASES[0]])]):
                    self.run_stage("pipeline/run")
                self.approve("documents")
                with patch.object(intelligence, "ask", return_value=dict(tests=[dict(id="Replace", actions=actions), f.BINDINGS[0]])):
                    self.run_stage("resume")
                self.approve("automation")
                self.run_stage("resume")
                attempt = self.r["attempts"][-1]
                self.assertEqual(attempt["results"]["Replace"]["status"], "passed")
                self.assertEqual(self.r["defects"], [])
                for source in ("ExtentReports results", "Allure results", "Execution log"):
                    self.assertEqual(attempt["validation"]["checks"][source], "match", source)

    def test_reuse_approved_dataset(self):
        self.call("tools/dataset/create", dict(name="Zero", environment="Lab",
                  mode="sequence", start=0, count=1, expected="Rejected"))
        item = self.c.get("/api/datasets").json["datasets"][0]
        self.call("tools/dataset/approve", dict(id=item["id"], hash=item["hash"], confirmed=True))
        for engine in ("python", "java"):
            if engine == "java":
                self.r = self.call("/api/runs", dict(prompt="Test quantity for zero and one values",
                                   url=self.url, confirmed=True), 201)
                self.base = "/api/runs/"+self.r["run_id"]+"/"
                self.call("inputs", dict(engine=engine), method="PATCH")
            with patch.object(intelligence, "ask", side_effect=[f.STORY, {"cases": f.CASES}]):
                self.run_stage("pipeline/run")
            self.r = self.call("tools/dataset/apply", dict(id=item["id"], case="Invalid",
                               hash=self.r["documents"]["hash"]))
            self.approve("documents")
            key = self.r["documents"]["body"]["cases"][-1]["id"]
            plan = copy.deepcopy(f.BINDINGS)
            plan.append(dict(copy.deepcopy(plan[1]), id=key))
            with patch.object(intelligence, "ask", return_value=dict(tests=plan)):
                self.run_stage("resume")
            self.approve("automation")
            self.run_stage("resume")
            a = self.r["attempts"][-1]
            self.assertEqual(a["datasets"][key]["hash"], item["hash"])
            self.assertEqual(a["datasets"][key]["version"], item["version"])
            self.assertEqual(a["results"][key]["status"], "passed")
            for source in ("Dataset "+key, "ExtentReports results", "Allure results"):
                self.assertEqual(a["validation"]["checks"][source], "match", source)
            print(engine, "approved sequence version", item["version"], "rejection and native results matched")
