"""Local Responses API fixture. Never reads credentials or forwards requests."""

import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    called = False

    def do_POST(self):  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        request = json.loads(body)
        schema = request.get("text", {}).get("format", {}).get("schema", {})
        branch_request = schema.get("required") == ["branch"]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def emit(kind: str, **data: object):
            event = json.dumps(dict(type=kind, **data))
            self.wfile.write(f"event: {kind}\ndata: {event}\n\n".encode())

        emit("response.created", response={"id": "resp_46"})
        if (
            branch_request
            or request["model"] != "gpt-5.4"
            or b"function_call_output" in body
            or Handler.called
        ):
            text = "Fixture complete"
            if branch_request:
                text = json.dumps({"branch": "fixture-audit-" + secrets.token_hex(4)})
            item = {
                "type": "message",
                "role": "assistant",
                "id": "msg_46",
                "content": [{"type": "output_text", "text": text}],
            }
        else:
            Handler.called = True
            cmd = (
                "echo 'assert 2 + 2 == 4' > check46.py "
                "&& python3 check46.py && echo passed > result46"
            )
            if os.path.exists("/usr/local/bin/verify-sandbox"):
                cmd = "/usr/local/bin/verify-sandbox > audit46.txt && " + cmd
            item = {
                "type": "function_call",
                "name": "exec_command",
                "call_id": "call_46",
                "id": "fc_46",
                "arguments": json.dumps({"cmd": cmd}),
            }
        emit("response.output_item.done", item=item)
        emit("response.completed", response={"id": "resp_46", "status": "completed"})


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8199), Handler).serve_forever()
