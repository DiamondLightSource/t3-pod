# Run the test suites

For release checks on a rootless Podman host and the b8 baseline, see
[](acceptance.md).

For a worked T3 issue-to-PR example and setup instructions, see
[](pr-super-cycle.md).

```bash
uv sync
uv run pytest
uv run pyright src tests
uv run pre-commit run --all-files
uv run --locked t3-pod build
uv run --locked python -m tests.relay_smoke dedicated default
uv run --locked python -m tests.providers
uv run --locked python -m tests.smoke
```

`tests/image.sh IMAGE` checks a built image with Docker, without a desktop
or credentials. CI runs it on x86-64 and ARM64.

The TCP grant smoke test uses a disposable rootless workspace and synthetic
listeners on the host's LAN address. It checks that a grant of that own
address is refused, then lifts the refusal so the address stands in for a
device, and grants it by address and by a host name that resolves only in
the launcher. It checks clients by name and
address, refused ungranted ports and addresses, a live grant, revoking an
open connection and, in the default profile, a reused container. Choose
`dedicated` or `devcontainer` and `default` or `strict`; the devcontainer
run also uses the image's `ssh`, `telnet` and `nc`. Run it from a folder that
allows executables, not `/tmp`.

The offline provider test runs two workspaces against a disposable
profile. It checks Claude skill discovery, concurrent writes, file
replacement, recreation and isolation with a loopback model fixture.

The opt-in smoke test runs a real T3 server and Codex with a scripted
local model. It checks a worktree edit and test, branch naming,
browser pairing and reopening, broker shutdown, cross-project provider
history, optional read-only file access, and persistence after recreation.
It requires live PyPI access and a supported local browser.
It needs no provider login. No live model inference is tested.

For the browser-free, two-image test and manual release checks, see
[](migration.md).
