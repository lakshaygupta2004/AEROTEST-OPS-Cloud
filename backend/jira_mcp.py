"""Optional read-only Jira story-key discovery through an admin-approved MCP gateway."""
import json
import os
import re
from urllib.parse import urlsplit

import requests

from .db import Problem, require
from .jira_source import project_key


def stories(project, *, discovery_only=False, local_tool=None, arguments=None):
    require(project == project_key(), "Project not authorized", 403)
    url = os.getenv("JIRA_MCP_URL", "")
    tool = os.getenv("JIRA_MCP_STORIES_TOOL", "")
    token = os.getenv("JIRA_MCP_TOKEN", "")
    local=url=='http://127.0.0.1:8000/mcp' and len(token)>=40
    require(not local_tool or local,'Local tools unavailable',403)
    require(local or re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9._~-]*)*", url)
            and urlsplit(url).hostname and re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", tool),
            "Configure an approved HTTPS Jira MCP gateway and read-only story tool", 503)
    version = "2025-06-18"
    headers = {"Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = "Bearer " + token

    def rpc(method, params, seq=None):
        payload = dict(jsonrpc="2.0", method=method, params=params)
        if seq:
            payload["id"] = seq
        post=requests.post
        if local:
            session=requests.Session()
            session.trust_env=False
            post=session.post
        with post(url, headers=dict(headers), json=payload, timeout=(5, 15),
                           allow_redirects=False, stream=True) as res:
            res.raise_for_status()
            if not seq and res.status_code == 202:
                return
            if res.status_code != 200 or not seq:
                raise ValueError
            if seq == 1 and "Mcp-Session-Id" in res.headers:
                sid = res.headers["Mcp-Session-Id"]
                if not re.fullmatch(r"[!-~]{1,512}", sid):
                    raise ValueError
                headers["Mcp-Session-Id"] = sid
            content = bytearray()
            for chunk in res.iter_content(16384):
                content.extend(chunk)
                if len(content) > 1048576:
                    raise ValueError
            reply = json.loads(content)
            if (reply.get("jsonrpc") != "2.0" or type(reply.get("id")) is not int
                    or reply["id"] != seq or "error" in reply):
                raise ValueError
            return reply["result"]

    try:
        init = rpc("initialize", dict(protocolVersion=version, capabilities={},
                   clientInfo=dict(name="aerotest", version="1")), 1)
        if init["protocolVersion"] != version:
            raise ValueError
        headers["MCP-Protocol-Version"] = version
        rpc("notifications/initialized", {})
        specs=rpc("tools/list", {}, 2)["tools"]
        if local_tool:
            spec,=[t for t in specs if t["name"]==local_tool and t["annotations"]["readOnlyHint"] is True]
            result=rpc("tools/call",dict(name=local_tool,arguments=arguments or {}),3)
            if result.get('isError'):raise ValueError
            return result['structuredContent']
        spec, = [t for t in specs if t["name"] == tool]
        schema = spec["inputSchema"]
        if (spec.get("annotations", {}).get("readOnlyHint") is not True
                or schema["type"] != "object" or set(schema["properties"]) != {"project"}
                or schema["properties"]["project"]["type"] != "string"
                or schema["required"] != ["project"]):
            raise ValueError
        if discovery_only:
            return True
        result = rpc("tools/call", dict(name=tool, arguments=dict(project=project)), 3)
        data = result["structuredContent"]
        keys = data["keys"]
        if (result.get("isError", False) is not False or set(data) != {"keys"}
                or not isinstance(keys, list) or len(keys) > 1000
                or not all(re.fullmatch(project + r"-[1-9][0-9]{0,17}", k) for k in keys)):
            raise ValueError
        return list(dict.fromkeys(keys))
    except (requests.RequestException, ValueError, KeyError, AttributeError, TypeError, RecursionError):
        raise Problem("Jira MCP discovery failed. Check the gateway contract or choose Jira REST.", 502) from None
