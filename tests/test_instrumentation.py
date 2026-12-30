import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
import test_live as host
import test_studio


class Instrumentation(unittest.TestCase):
    setUp=host.Live.setUp
    call=host.Live.call
    start=test_studio.Studio.start
    frame=test_studio.Studio.frame
    wait=test_studio.Studio.wait
    control=test_studio.Studio.control

    def test_redacted_browser_errors(self):
        def diagnostics():
            return """<main><input aria-label="test" required role="searchbox">
                <img src="/blocked?data=private-marker"></main>
                <script>console.warn("private-marker");throw Error("private-marker")</script>"""
        with patch.dict(host.fixture.view_functions,home=diagnostics):
            self.start()
            result=self.frame(lambda f:any(e.get("failed") for e in f["events"]))
            self.assertTrue(any(e.get("console")=="warning" for e in result["events"]))
            self.assertTrue(any(e.get("error") for e in result["events"]))
            self.assertTrue(any(e.get("reason") for e in result["events"]))
            self.assertTrue(any(n["role"]=="searchbox" and n["required"] for n in result["dom"]))
            self.assertNotIn("private-marker",str(result))
            self.control("stop")
            self.wait(lambda s:s["status"]=="closed")

    def test_console_appends_without_detaching_existing_lines(self):
        server=make_server("127.0.0.1",0,host.app,threaded=True,request_handler=host.Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            try:
                page=browser.new_page()
                page.set_default_timeout(8000)
                page.goto(f"http://127.0.0.1:{server.server_port}/live")
                page.wait_for_selector("#pipeline")
                page.click('[data-side-nav="agent04"]')
                with patch.dict(host.os.environ,AEROTEST_ALLOW_INTERACTIVE_TERMINAL="true"):
                    page.select_option("#ls-command","python diagnostics")
                    page.click("#ls-start")
                    line=page.locator("#ls-log span:text('Local Python diagnostics')")
                    line.wait_for()
                    original=line.element_handle()
                    try:
                        page.fill("#ls-line","runtime")
                        page.click("#ls-send")
                        page.wait_for_selector("#ls-log span:text('Python 3.12')")
                        self.assertTrue(original.evaluate("e=>e.isConnected"))
                        self.assertEqual(original.evaluate("e=>getComputedStyle(e).color"),"rgb(56, 185, 137)")
                        page.fill("#ls-search","Python 3.12")
                        page.wait_for_function("!document.querySelector('#ls-log').textContent.includes('Local Python diagnostics')")
                        page.fill("#ls-search","")
                        line.wait_for()
                        self.assertEqual(line.evaluate("e=>getComputedStyle(e).color"),"rgb(56, 185, 137)")
                    finally:
                        page.click("#ls-stop")
                        page.wait_for_selector("#ls-status:text('closed')")
            finally:
                browser.close()

    def test_graph_grid_and_console_rendering(self):
        server=make_server("127.0.0.1",0,host.app,threaded=True,request_handler=host.Quiet)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page()
            page.set_default_timeout(8000)
            page.goto(f"http://127.0.0.1:{server.server_port}/live")
            page.wait_for_selector("#pipeline")
            for node in page.locator("[data-graph-node]").evaluate_all("els=>els.map(e=>e.dataset.graphNode)"):
                page.click('[data-graph-node="'+node+'"]')
                page.wait_for_selector("#run")
                page.click('[data-side-nav="overview"]')
            page.click("#open-agent02")
            for value in ("B","A"):
                page.click("#case-add")
                page.locator("tbody tr").last.locator("textarea").first.fill(value)
            page.click("#case-grid thead button:text-is('id')")
            self.assertEqual(page.input_value('[aria-label="id 1"]'),"A")
            page.on("dialog",lambda d:d.accept())
            page.locator("button:text-is('Remove')").first.click()
            self.assertEqual(page.input_value('[aria-label="id 1"]'),"B")
            page.click('[data-side-nav="agent04"]')
            with patch.dict(host.os.environ,AEROTEST_ALLOW_INTERACTIVE_TERMINAL="true"):
                page.select_option("#ls-command","python diagnostics")
                page.click("#ls-start")
                line=page.locator("#ls-log span:text('Local Python diagnostics')")
                line.wait_for()
                self.assertEqual(line.evaluate("e=>getComputedStyle(e).color"),"rgb(56, 185, 137)")
                page.click("#ls-stop")
                page.wait_for_selector("#ls-status:text('closed')")
            browser.close()
