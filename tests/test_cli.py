import subprocess
import sys

from t3_pod import __version__


def test_cli_version():
    cmd = [sys.executable, "-m", "t3_pod", "--version"]
    assert subprocess.check_output(cmd).decode().strip() == __version__
