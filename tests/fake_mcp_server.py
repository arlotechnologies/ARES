"""A tiny Model Context Protocol server for tests: two tools over stdio."""
import json
import sys

TOOLS = [
    {"name": "echo", "description": "Repeat the text back", "annotations": {"readOnlyHint": True},
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}, "extra": {"type": "object"}},
                     "required": ["text"]}},
    {"name": "wipe", "description": "Erase everything", "annotations": {"destructiveHint": True},
     "inputSchema": {"type": "object", "properties": {}}},
]
for line in sys.stdin:
    message = json.loads(line)
    method, call_id = message.get("method"), message.get("id")
    if call_id is None:
        continue
    if method == "initialize":
        result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "1"}}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        args = message["params"]["arguments"]
        if message["params"]["name"] == "echo":
            result = {"content": [{"type": "text", "text": "echo: " + args["text"]}]}
        else:
            result = {"content": [{"type": "text", "text": "refused"}], "isError": True}
    else:
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": call_id, "error": {"code": -32601, "message": "unknown"}}) + "\n")
        sys.stdout.flush()
        continue
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": call_id, "result": result}) + "\n")
    sys.stdout.flush()
