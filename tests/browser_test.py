"""Pair a disposable confined Chrome profile via its private control pipe."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from t3_pod import window
from t3_pod.endpoint import Endpoint
from t3_pod.pairing import browser_url


def visit(endpoint: Endpoint, profile: Path, first: bool):
    passed: list[bool] = []

    def control(read: int, write: int):
        buffer = b""
        counter = 0

        def call(
            method: str,
            params: dict[str, Any] | None = None,
            session: str | None = None,
        ) -> dict[str, Any]:
            nonlocal buffer, counter
            counter += 1
            request: dict[str, Any] = {
                "id": counter,
                "method": method,
                "params": params or {},
            }
            if session:
                request["sessionId"] = session
            os.write(write, json.dumps(request).encode() + b"\0")
            while True:
                while b"\0" not in buffer:
                    block = os.read(read, 65536)
                    if not block:
                        raise EOFError
                    buffer += block
                row, buffer = buffer.split(b"\0", 1)
                response = json.loads(row)
                if response.get("id") == counter:
                    return response.get("result", {})

        try:
            pages: list[dict[str, Any]] = []
            for _ in range(100):
                pages = [
                    p
                    for p in call("Target.getTargets")["targetInfos"]
                    if p["type"] == "page"
                ]
                if pages:
                    break
                time.sleep(0.1)
            session = call(
                "Target.attachToTarget",
                {"targetId": pages[0]["targetId"], "flatten": True},
            )["sessionId"]
            pair, size = False, 0
            for _ in range(80):
                time.sleep(0.4)
                result = call(
                    "Runtime.evaluate",
                    {
                        "expression": """JSON.stringify([
                             location.pathname,
                             document.body.innerText.includes('Run the fixture test'),
                             document.body.innerText.includes('Pairing token'),
                             document.body.innerText.length])"""
                    },
                    session,
                )
                value = result.get("result", {}).get("value")
                if value:
                    _path, found, pair, size = json.loads(value)
                    if found and not pair:
                        # Verify module resolution on first pairing and reopen
                        # without starting an actual provider login.
                        auth = call(
                            "Runtime.evaluate",
                            {
                                "awaitPromise": True,
                                "expression": """(async () => {
                                    const url =
                                        '/assets/AddProviderInstanceDialog-BxkObeRg.js';
                                    const dialog = await import(url);
                                    return isSecureContext &&
                                        location.origin === 'http://127.0.0.1:3773' &&
                                        dialog === await import(url + '?t3-pod-auth=1')
                                        && dialog.p('fixture') === 'client';
                                })()""",
                            },
                            session,
                        )
                        if auth.get("result", {}).get("value") is True:
                            passed.append(True)
                        else:
                            print("provider module or secure context check failed")
                        break
            if not passed:
                print("fixture missing", pair, size)
            call("Browser.close")
        except EOFError:
            pass
        finally:
            os.close(read)
            os.close(write)

    with window.Confined(3773, endpoint.connect) as confined:
        window.restrict(profile)
        browser = window.find_browser(os.environ)
        assert browser
        cmd = window.browser_command(browser, profile, 3773)
        url = browser_url(endpoint, profile)
        if ("#token=" in url) != first:
            raise RuntimeError("Unexpected pairing state")
        cmd[-1] = "--app=" + url
        cmd[1:1] = ["--headless", "--remote-debugging-pipe"]
        deadline = time.monotonic() + 55
        confined.run(
            cmd, quiet=True, until=lambda: time.monotonic() > deadline, control=control
        )
    if not passed:
        raise RuntimeError("No authenticated fixture thread")
    print("Authenticated thread visible", flush=True)


if __name__ == "__main__":
    endpoint = Endpoint(sys.argv[1])
    window.check()
    with tempfile.TemporaryDirectory() as folder:
        visit(endpoint, Path(folder), True)
        visit(endpoint, Path(folder), False)
