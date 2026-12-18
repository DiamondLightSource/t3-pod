#!/bin/bash
# Check a built image with Docker, without a desktop or credentials.
set -euxo pipefail
image=$1

# The default profile's user. Docker's own seccomp and AppArmor profiles stop
# Chrome from creating its sandbox.
cid=$(docker run -d --user 0 -e IS_SANDBOX=1 --security-opt seccomp=unconfined \
    --security-opt apparmor=unconfined "$image")
trap 'docker logs "$cid"; docker rm -f "$cid"' EXIT

docker exec "$cid" sh -ec 'uname -m; t3 --version; codex --version; claude --version; uv --version; uvx --version'
docker exec "$cid" sh -ec 'test "$UV_PROJECT_ENVIRONMENT" = .venv-pod; test "$TOX_WORK_DIR" = .tox-pod'
# uv sync from a subfolder makes the root's .venv-pod and leaves .venv alone.
docker exec "$cid" sh -ec 'cd "$(mktemp -d)"; mkdir .venv sub; touch .venv/keep
    printf "[project]\nname = \"x\"\nversion = \"0\"\n" > pyproject.toml
    cd sub; uv sync -q --offline --python python3; cd ..
    test -x .venv-pod/bin/python; test "$(ls -A .venv)" = keep'
docker exec "$cid" curl -fsS --retry 30 --retry-connrefused --retry-delay 1 \
    -o /dev/null http://127.0.0.1:3773/
docker exec -i "$cid" python3 - < "$(dirname "$0")/claude_turn.py"

# Chrome refuses to start if it has no sandbox.
docker exec "$cid" timeout 60 t3-browser --user-data-dir=/tmp/browser-check \
    --dump-dom 'data:text/html,<script>document.write(6*7)</script>' | grep -w 42

# t3-display starts one Xpra server with a private password, and reuses it.
docker exec "$cid" sh -ec 'test "$DISPLAY" = :100; t3-display
    p=$(t3-display --password); t3-display; test "$(t3-display --password)" = "$p"
    test "$(stat -c %a ~/.xpra/t3-display.password)" = 600; test -S /tmp/.X11-unix/X100'

# Xpra loads the window encoder only when a client attaches. Exercise it
# over the local socket without installing a desktop client in the image.
docker exec -i "$cid" python3 - <<'PY'
import socket
from xpra import __version__
from xpra.net.protocol.header import FLAGS_RENCODEPLUS, pack_header, unpack_header
from xpra.net.rencodeplus import rencodeplus

caps = dict(version=__version__, username="root", rencodeplus=True,
            windows=True, encodings=["rgb", "rgb24", "rgb32"])
hello = rencodeplus.dumps(("hello", caps))
with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(5)
    client.connect("\0xpra/100")
    client.sendall(pack_header(FLAGS_RENCODEPLUS, 0, 0, len(hello)) + hello)
    stream = client.makefile("rb")
    size = unpack_header(stream.read(8))[-1]
    packet = rencodeplus.loads(stream.read(size))
    assert packet[0] == "hello", packet[0]
PY
