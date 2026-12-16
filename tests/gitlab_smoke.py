"""Opt-in read checks inside a disposable t3-pod. See docs/how-to/dls.md."""

import argparse
import re
import subprocess
from urllib.parse import quote


def check(host: str, project: str, granted: bool) -> None:
    def run(label: str, *args: str, expected: bytes | None) -> None:
        try:
            result = subprocess.run(
                ["/usr/local/bin/glab", "--hostname", host, *args],
                cwd="/",
                env={
                    "PATH": "/usr/bin:/bin",
                    "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_TERMINAL_PROMPT": "0",
                },
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=75,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise SystemExit(f"FAIL {label} (client unavailable or timeout)") from None
        if expected is not None:
            ok = result.returncode == 0 and (
                not expected or result.stdout.strip() == expected
            )
        else:
            ok = result.returncode == 1 and result.stderr.strip() == (
                b"GitLab broker returned HTTP 403 Forbidden"
            )
        if not ok:
            raise SystemExit(f"FAIL {label}")
        print(f"PASS {label}")

    endpoint = f"projects/{quote(project, safe='')}/issues"
    if not granted:
        run("no grants", "list", expected=b"No active GitLab grants.")
        run("read denied", "api", endpoint, expected=None)
        return
    run("only readonly", "list", expected=f"{host} readonly".encode())
    run(
        "ungranted profile denied",
        "--profile",
        "absent",
        "api",
        endpoint,
        expected=None,
    )
    run("empty issue list", "api", endpoint, expected=b"[]")
    run(
        "Git HEAD",
        "git",
        "ls-remote",
        "--exit-code",
        f"https://{host}/{project}.git",
        "HEAD",
        expected=b"",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["denied", "granted"])
    parser.add_argument("host")
    parser.add_argument("project", help="group/project without .git")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9.-]+", args.host) or not re.fullmatch(
        r"[A-Za-z0-9_][\w.-]*(?:/[A-Za-z0-9_][\w.-]*)+", args.project, re.ASCII
    ):
        parser.error("Use a lowercase DNS name and a project path")
    check(args.host, args.project, args.phase == "granted")
