# Run the test suites

For a worked T3 issue-to-PR example and setup instructions, see
[](pr-super-cycle.md).

```bash
uv sync
uv run pytest
uv run pyright src tests
uv run pre-commit run --all-files
uv run --locked t3-pod build
uv run --locked python -m tests.relay_smoke
uv run --locked python -m tests.providers
uv run --locked python -m tests.smoke
```

The relay smoke test uses a disposable rootless workspace and substitutes
a host loopback echo fixture for the approved address.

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
