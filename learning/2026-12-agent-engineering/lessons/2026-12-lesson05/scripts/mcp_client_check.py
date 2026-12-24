#!/usr/bin/env python3.13
"""Starts mcp_tires.py as Claude Desktop would (a child process on stdio) and checks its replies."""
import json
import subprocess
import sys
from pathlib import Path

server = subprocess.Popen([sys.executable, str(Path(__file__).with_name("mcp_tires.py"))],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
failures = 0
number = 0


def send(method, params=None, notify=False):
    global number
    message = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}
    if not notify:
        number += 1
        message["id"] = number
    server.stdin.write(json.dumps(message) + "\n")
    server.stdin.flush()
    return None if notify else json.loads(server.stdout.readline())


def check(label, ok):
    global failures
    failures += not ok
    print("PASS" if ok else "FAIL", label)


def call(arguments, meta=None):
    return send("tools/call", {"name": "tire_requirement", "arguments": arguments, **(meta or {})})


print("-- initialize handshake (2025-11-25 and earlier)")
r = send("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                        "clientInfo": {"name": "check", "version": "1"}})
check("initialize returns 2025-11-25", r["result"]["protocolVersion"] == "2025-11-25")
send("notifications/initialized", notify=True)
r = send("tools/list")
check("tools/list names tire_requirement", [t["name"] for t in r["result"]["tools"]] == ["tire_requirement"])
r = call({"torque_ftlb": 500})
result = json.loads(r["result"]["content"][0]["text"])
print("AWD mu", result["awd"]["required_mu"], "| rear drive mu", result["two_wheel_rear_drive"]["required_mu"])
check("tools/call returns the hand-computed values",
      (result["awd"]["required_mu"], result["two_wheel_rear_drive"]["required_mu"]) == (1.006, 1.442))
r = call({"torque_ftlb": -1})
print("bad input reply:", r["result"]["content"][0]["text"])
check("bad input is a tool error", r["result"]["isError"] is True)
r = send("tools/call", {"name": "nope", "arguments": {}})
check("unknown tool is error -32602", r["error"]["code"] == -32602)

print("-- per-request metadata (2026-07-28)")
meta = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
                  "io.modelcontextprotocol/clientCapabilities": {}}}
r = send("server/discover", meta)
check("server/discover lists 2026-07-28", r["result"]["supportedVersions"] == ["2026-07-28"])
r = send("tools/list", meta)
check("tools/list marks resultType complete", r["result"]["resultType"] == "complete")
r = call({"torque_ftlb": 500, "torque_at": "axle"}, meta)
check("tools/call works", r["result"]["isError"] is False)
r = send("tools/list", {"_meta": {"io.modelcontextprotocol/protocolVersion": "1900-01-01"}})
check("unknown version is error -32022", r["error"]["code"] == -32022)

server.stdin.close()
server.wait(timeout=10)
print("failures:", failures)
sys.exit(1 if failures else 0)
