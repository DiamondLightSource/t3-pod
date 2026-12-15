import ipaddress
from collections.abc import Generator
from pathlib import Path
from unittest.mock import patch

import pytest

from t3_pod import relay, settings

# The test host's own address, whatever addresses the real host has.
OWN = ipaddress.IPv4Network("198.51.100.7/32")


@pytest.fixture(autouse=True)
def own_addresses() -> Generator[None]:
    with patch.object(relay, "own_addresses", return_value=[OWN]):
        yield


@pytest.fixture(autouse=True)
def host_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep tests from reading the real ~/.config/t3-pod/config.toml."""
    path = tmp_path / "config.toml"
    monkeypatch.setattr(settings, "config_path", lambda: path)
    return path
