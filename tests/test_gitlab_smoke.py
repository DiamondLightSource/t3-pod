"""Exercise the site checklist without GitLab or a running pod."""

from subprocess import CompletedProcess
from unittest.mock import patch

import pytest

from .gitlab_smoke import check

DENIED = CompletedProcess(
    ["glab"], 1, b"", b"GitLab broker returned HTTP 403 Forbidden"
)
EMPTY = CompletedProcess(["glab"], 0, b"No active GitLab grants.", b"")


def test_grant_cycle(capsys: pytest.CaptureFixture[str]):
    with patch("subprocess.run") as run:
        run.side_effect = [
            EMPTY,
            DENIED,
            CompletedProcess([], 0, b"git.example.org readonly", b""),
            DENIED,
            CompletedProcess([], 0, b"[]", b""),
            CompletedProcess([], 0, b"private ref", b""),
            EMPTY,
            DENIED,
        ]
        for granted in (False, True, False):
            check("git.example.org", "group/repo", granted)
        assert run.call_args_list[3].args[0][-4:] == [
            "--profile",
            "absent",
            "api",
            "projects/group%2Frepo/issues",
        ]
    output = capsys.readouterr()
    assert output.out.count("PASS") == 8
    assert "private" not in output.out + output.err


@pytest.mark.parametrize("status", [0, 1])
def test_denial_requires_broker_refusal(
    status: int, capsys: pytest.CaptureFixture[str]
):
    with patch("subprocess.run") as run:
        run.side_effect = [EMPTY, CompletedProcess([], status, b"private", b"private")]
        with pytest.raises(SystemExit, match="^FAIL read denied$"):
            check("git.example.org", "group/repo", False)
    output = capsys.readouterr()
    assert "private" not in output.out + output.err
