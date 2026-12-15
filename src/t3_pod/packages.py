"""Publish selected Ubuntu executables without running package scripts."""

import subprocess
import tempfile
from pathlib import Path

from .control import command
from .runtime import Workspace, require_archives

TOOLS = ("tree", "hello")


# A fresh non-root helper has neither the project nor the agent's home, sockets
# or environment. Only the selected executable crosses back over stdout.
FETCH = r"""set -eu
cd /tmp
mkdir lists lists/partial empty
echo 'Dir::Etc::Parts "/tmp/empty";' > /tmp/apt.conf
export APT_CONFIG=/tmp/apt.conf
key=/usr/share/keyrings/ubuntu-archive-keyring.gpg
for suite in resolute resolute-updates resolute-security; do
    host=archive.ubuntu.com
    if [ "$suite" = resolute-security ]; then host=security.ubuntu.com; fi
    echo "deb [signed-by=$key] https://$host/ubuntu $suite main universe"
done > sources.list
socat TCP-LISTEN:8181,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/archive.sock &
apt() {
    apt-get -o Dir::Etc::sourcelist=/tmp/sources.list \
        -o Dir::Etc::sourceparts=- -o Dir::State::lists=/tmp/lists \
        -o Acquire::Languages=none -o Acquire::https::AllowRedirect=false \
        -o Acquire::https::Proxy=http://127.0.0.1:8181 "$@" >&2
}
apt update --error-on=any
apt download "$1"
dpkg-deb -x ./*.deb unpacked
file=unpacked/usr/bin/$1
test -f "$file" && test ! -L "$file" && test -x "$file" || exit 1
cat "$file"
"""


def install(workspace: Workspace, name: str):
    if name not in TOOLS:
        raise ValueError("Unsupported live package")
    cid = workspace.current()
    record = workspace.state / cid / "live"
    if not record.is_file():
        raise ValueError("Start with --live-tools to enable package downloads")
    image, directory = record.read_text().splitlines()
    folder = record.parent
    require_archives(command(folder, "list", []))
    archive = folder / "archive"
    if not archive.is_socket():
        raise ValueError("Archive proxy unavailable")
    with tempfile.NamedTemporaryFile(dir=workspace.state, delete=False) as output:
        path = Path(output.name)
        try:
            subprocess.run(
                [
                    "podman",
                    "run",
                    "--rm",
                    "--pull=never",
                    "--network=none",
                    "--userns=keep-id:uid=1000,gid=1000",
                    "--user=1000:1000",
                    "--cap-drop=all",
                    "--security-opt=no-new-privileges",
                    "--security-opt=label=disable",
                    "--read-only",
                    "--http-proxy=false",
                    "--workdir=/tmp",
                    "--mount",
                    f"type=bind,src={archive},dst=/archive.sock,ro,bind-nonrecursive",
                    "--entrypoint=/usr/bin/env",
                    image,
                    "-i",
                    "HOME=/tmp",
                    "PATH=/usr/bin:/bin",
                    "/bin/sh",
                    "-c",
                    FETCH,
                    "fetch",
                    name,
                ],
                stdout=output,
                check=True,
            )
            if workspace.current() != cid or not path.stat().st_size:
                raise ValueError("Session changed or empty download")
            require_archives(command(folder, "list", []))
            path.chmod(0o555)
            path.replace(Path(directory) / name)
        finally:
            path.unlink(missing_ok=True)
