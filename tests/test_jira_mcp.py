import json
import os
import unittest
from unittest.mock import patch
from backend import jira_mcp as m


class Response:
    def __init__(self, seq, result):
        self.status_code = 200 if seq else 202
        self.headers = {"Mcp-Session-Id": "synthetic"} if seq == 1 else {}
        self.body = json.dumps(dict(jsonrpc="2.0", id=seq, result=result)).encode()

    def raise_for_status(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def iter_content(self, size):
        yield self.body


class JiraMCP(unittest.TestCase):
    def setUp(self):
        config = patch.dict(os.environ, JIRA_PROJECT="QA", JIRA_BASE_URL="https://jira.invalid",
                            JIRA_MCP_URL="https://gateway.invalid/mcp", JIRA_MCP_STORIES_TOOL="stories",
                            JIRA_MCP_TOKEN="")
        config.start()
        self.addCleanup(config.stop)
        self.spec = dict(name="stories", annotations=dict(readOnlyHint=True),
                         inputSchema=dict(type="object", properties=dict(project=dict(type="string")),
                                          required=["project"]))
        self.result = dict(structuredContent=dict(keys=["QA-1", "QA-1", "QA-2"]))
        self.calls = []

    def post(self, url, **kw):
        self.assertEqual(url, "https://gateway.invalid/mcp")
        self.assertFalse(kw["allow_redirects"])
        msg = kw["json"]
        self.calls.append(msg["method"])
        seq = msg.get("id")
        if seq != 1:
            self.assertEqual(kw["headers"]["Mcp-Session-Id"], "synthetic")
        if seq == 3:
            self.assertEqual(msg["params"], dict(name="stories", arguments=dict(project="QA")))
        return Response(seq, {1: dict(protocolVersion="2025-06-18"), 2: dict(tools=[self.spec]),
                              3: self.result}.get(seq))

    def test_discovery(self):
        with patch.object(m.requests, "post", self.post):
            self.assertEqual(m.stories("QA"), ["QA-1", "QA-2"])
            self.assertEqual(self.calls, ["initialize", "notifications/initialized", "tools/list", "tools/call"])

    def test_scope(self):
        with patch.object(m.requests, "post") as post:
            with self.assertRaises(m.Problem):
                m.stories("BAD")
            for url in ("", "http://gateway.invalid", "https://user@gateway.invalid", "https://gateway.invalid/?x=1"):
                with patch.dict(os.environ, JIRA_MCP_URL=url), self.assertRaises(m.Problem):
                    m.stories("QA")
            post.assert_not_called()

    def test_schema(self):
        self.spec["annotations"]["readOnlyHint"] = False
        with patch.object(m.requests, "post", self.post), self.assertRaises(m.Problem):
            m.stories("QA")
        self.assertNotIn("tools/call", self.calls)

    def test_output(self):
        with patch.object(m.requests, "post", self.post):
            for keys in (["BAD-2"], ["QA-0"], [None], "QA-1", ["QA-1"] * 1001):
                self.result["structuredContent"]["keys"] = keys
                with self.assertRaises(m.Problem):
                    m.stories("QA")
