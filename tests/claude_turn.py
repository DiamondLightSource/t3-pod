"""Exercise Claude Code's first prompt against a loopback-only Messages fixture."""

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        response = {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-4-6",
            "content": [{"type": "text", "text": "AUTO_OK"}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 4},
        }
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(response).encode())


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = {
            **os.environ,
            "NO_PROXY": "127.0.0.1",
            "no_proxy": "127.0.0.1",
            "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}",
            "ANTHROPIC_API_KEY": "fixture",
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        }
        result = subprocess.run(
            [
                "claude",
                "--permission-mode",
                "auto",
                "--verbose",
                "--output-format",
                "stream-json",
                "-p",
                "reply AUTO_OK",
            ],
            env=env,
            stdout=subprocess.PIPE,
            check=False,
            stdin=subprocess.DEVNULL,
            timeout=20,
            text=True,
        )
        events = [json.loads(line) for line in result.stdout.splitlines()]
        if result.returncode or not events or events[-1].get("result") != "AUTO_OK":
            raise SystemExit(f"Claude fixture failed {result.stdout!r}")
        init = next(e for e in events if e.get("subtype") == "init")
        assert {"gh-auth", "verify-sandbox"} <= set(init["skills"])
        print("PASS Claude Code Auto first turn and image skills")
