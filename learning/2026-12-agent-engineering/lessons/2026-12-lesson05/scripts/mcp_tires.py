#!/usr/bin/env python3.13
"""Minimal MCP stdio server for the tire tool. Standard library only; not conformance tested.

Messages are one JSON object per line. Handles both styles of the protocol:
2026-07-28 (every request carries its version; server/discover) and the older initialize handshake.
"""
import json
import sys

from tire_run import DESCRIPTION, OPTIONAL, run_calc

MODERN = "2026-07-28"
LEGACY = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
INFO = {"name": "tires", "version": "0.1.0"}
TOOL = {
    "name": "tire_requirement",
    "description": DESCRIPTION,
    "inputSchema": {
        "type": "object",
        "properties": {"torque_ftlb": {"type": "number"},
                       "torque_at": {"type": "string", "enum": ["engine", "axle"]},
                       **{name: {"type": "number"} for name in OPTIONAL}},
        "required": ["torque_ftlb"],
        "additionalProperties": False,
    },
}


class RpcError(Exception):
    def __init__(self, code, message, data=None):
        super().__init__(message)
        self.body = {"code": code, "message": message, **({"data": data} if data else {})}


def handle(method, params):
    version = (params.get("_meta") or {}).get("io.modelcontextprotocol/protocolVersion")
    if version is not None and version != MODERN:
        raise RpcError(-32022, "Unsupported protocol version", {"supported": [MODERN], "requested": version})
    extra = {"resultType": "complete"} if version else {}

    if method == "initialize":
        asked = params.get("protocolVersion")
        return {"protocolVersion": asked if asked in LEGACY else LEGACY[0],
                "capabilities": {"tools": {}}, "serverInfo": INFO}
    if method == "server/discover":
        return {"resultType": "complete", "supportedVersions": [MODERN], "capabilities": {"tools": {}},
                "_meta": {"io.modelcontextprotocol/serverInfo": INFO}, "ttlMs": 0, "cacheScope": "private"}
    if method == "ping":
        return extra
    if method == "tools/list":
        return {**extra, "tools": [TOOL], **({"ttlMs": 0, "cacheScope": "private"} if version else {})}
    if method == "tools/call":
        if params.get("name") != TOOL["name"]:
            raise RpcError(-32602, "Unknown tool")
        args = params.get("arguments")
        if not isinstance(args, dict):
            raise RpcError(-32602, "arguments must be an object")
        try:
            text, failed = run_calc(args), False
        except RuntimeError as exc:
            text, failed = str(exc), True   # a tool error the model can read
        return {**extra, "content": [{"type": "text", "text": text}], "isError": failed}
    raise RpcError(-32601, "Method not found")


def main():
    for line in sys.stdin:            # stdout carries protocol messages only
        if not line.strip():
            continue
        request_id = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or "id" not in request:
                continue              # a notification: nothing to answer
            request_id = request["id"]
            reply = {"result": handle(request.get("method"), request.get("params") or {})}
        except json.JSONDecodeError:
            reply = {"error": {"code": -32700, "message": "Parse error"}}
        except RpcError as exc:
            reply = {"error": exc.body}
        except Exception as exc:      # keep the server up; details stay on stderr
            print(f"server error: {exc!r}", file=sys.stderr)
            reply = {"error": {"code": -32603, "message": "Internal error"}}
        print(json.dumps({"jsonrpc": "2.0", "id": request_id, **reply}), flush=True)


if __name__ == "__main__":
    main()
