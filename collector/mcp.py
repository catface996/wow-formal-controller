"""Minimal MCP client (streamable HTTP) for the WoW MCP servers listed in Kiro's mcp.json.

The server entries carry credentials in their headers. They are read at run time and never logged, printed or
written anywhere; requests are never redirected (a redirect would resend those headers to another host).

One request waits at most TIMEOUT_S (a call answers in ~100 ms; a stuck server must not hold a round or an action
for long). A client that failed is dropped with discard(): its session is ended on the server in the background."""
import json
import threading
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_CONFIG = Path.home() / ".kiro" / "settings" / "mcp.json"
PROTOCOL = "2025-03-26"
TIMEOUT_S = 2.5          # one HTTP request (was 8 s)
CLOSE_TIMEOUT_S = 1.0    # ending a dropped session: best effort


class McpError(Exception):
    """The server answered something unusable: the session is dropped and a new one is opened next round."""


class ToolError(Exception):
    """The tool ran and answered isError: the session itself is fine."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def load_server(name, config_path=DEFAULT_CONFIG):
    """-> (url, headers) of one server entry. Only https URLs are accepted."""
    path = Path(config_path).expanduser()
    servers = json.loads(path.read_text(encoding="utf-8")).get("mcpServers", {})
    if name not in servers:
        raise KeyError(f"{name} is not in {path}")
    url = servers[name].get("url")
    if not url or urlsplit(url).scheme != "https":
        raise ValueError(f"{name}: an https url is required")
    return url, dict(servers[name].get("headers") or {})


def discard(client, timeout=CLOSE_TIMEOUT_S):
    """End a client that is being dropped (best effort, in a daemon thread: never blocks the caller, never raises)."""
    close = getattr(client, "close", None)
    if close is None:
        return None

    def run():
        try:
            try:
                close(timeout=timeout)
            except TypeError:  # a client whose close() takes no timeout
                close()
        except Exception:  # noqa: BLE001  the session may already be gone
            pass

    t = threading.Thread(target=run, name="mcp-discard", daemon=True)
    t.start()
    return t


class Client:
    def __init__(self, server, config_path=DEFAULT_CONFIG, timeout=TIMEOUT_S):
        self.server = server
        self.url, self._headers = load_server(server, config_path)
        self.timeout = timeout
        self._open = urllib.request.build_opener(_NoRedirect()).open
        self.session = None
        self.protocol = None
        self._id = 0
        result = self._rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                          "clientInfo": {"name": "wow-collector", "version": "1"}})
        self.protocol = result.get("protocolVersion")
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def __repr__(self):  # never show the headers
        return f"Client({self.server})"

    def _request(self, method, data=None):
        headers = {**self._headers, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        if self.protocol:
            headers["MCP-Protocol-Version"] = self.protocol
        return urllib.request.Request(self.url, data=data, headers=headers, method=method)

    def _post(self, payload):
        req = self._request("POST", json.dumps(payload).encode("utf-8"))
        with self._open(req, timeout=self.timeout) as resp:
            if resp.headers.get("Mcp-Session-Id"):
                self.session = resp.headers["Mcp-Session-Id"]
            body = resp.read().decode("utf-8", "replace")
            ctype = resp.headers.get("Content-Type", "")
        if "id" not in payload or not body.strip():
            return None  # a notification: no answer expected
        if "text/event-stream" in ctype:
            for line in body.splitlines():
                if line.startswith("data:") and line[5:].strip():
                    try:
                        msg = json.loads(line[5:])
                    except ValueError:
                        continue
                    if isinstance(msg, dict) and msg.get("id") == payload["id"]:
                        return msg
            return None
        return json.loads(body)

    def _rpc(self, method, params):
        self._id += 1
        msg = self._post({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params})
        if not isinstance(msg, dict) or msg.get("id") != self._id:
            raise McpError(f"{self.server}: no answer to {method}")
        if "error" in msg:
            raise McpError(f"{self.server}: {method}: {str(msg['error'])[:200]}")
        if not isinstance(msg.get("result"), dict):
            raise McpError(f"{self.server}: {method}: no result")
        return msg["result"]

    def call(self, tool, **arguments):
        """Call a tool -> its JSON answer (structuredContent, or the text content parsed as JSON)."""
        res = self._rpc("tools/call", {"name": tool, "arguments": arguments})
        data = res.get("structuredContent")
        if data is None:
            text = "\n".join(c.get("text", "") for c in res.get("content") or [] if c.get("type") == "text")
            try:
                data = json.loads(text)
            except ValueError:
                data = text
        if res.get("isError"):
            raise ToolError(f"{tool}: {str(data)[:200]}")
        return data

    def close(self, timeout=CLOSE_TIMEOUT_S):
        """End the session on the server (best effort)."""
        if not self.session:
            return
        try:
            with self._open(self._request("DELETE"), timeout=timeout):
                pass
        except Exception:  # noqa: BLE001  the server may not support it, or the session is already gone
            pass
        self.session = None
