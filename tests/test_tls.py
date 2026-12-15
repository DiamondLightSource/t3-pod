import ssl
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from t3_pod import tls


def context_with(cas: int) -> MagicMock:
    context = MagicMock()
    context.cert_store_stats.return_value = {"x509_ca": cas}
    return context


@pytest.fixture(autouse=True)
def no_ca_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)


@pytest.mark.parametrize(
    "present, loaded",
    [
        ({tls.BUNDLES[0], tls.BUNDLES[1]}, tls.BUNDLES[0]),  # RHEL
        ({tls.BUNDLES[1], tls.BUNDLES[2]}, tls.BUNDLES[1]),
        (set[str](), None),
    ],
)
def test_empty_default_loads_first_present_bundle(
    present: set[str], loaded: str | None
):
    context = context_with(0)

    def is_file(path: Path) -> bool:
        return str(path) in present

    with (
        patch("ssl.create_default_context", return_value=context),
        patch.object(Path, "is_file", is_file),
    ):
        assert tls.tls_context() is context
    if loaded:
        context.load_verify_locations.assert_called_once_with(cafile=loaded)
    else:
        context.load_verify_locations.assert_not_called()


@pytest.mark.parametrize("name", ["SSL_CERT_FILE", "SSL_CERT_DIR"])
def test_env_override_is_respected(monkeypatch: pytest.MonkeyPatch, name: str):
    monkeypatch.setenv(name, "/somewhere")
    context = context_with(0)
    with patch("ssl.create_default_context", return_value=context):
        tls.tls_context()
    context.load_verify_locations.assert_not_called()


def test_populated_default_is_left_alone():
    context = context_with(140)
    with patch("ssl.create_default_context", return_value=context):
        tls.tls_context()
    context.load_verify_locations.assert_not_called()


def test_real_context_keeps_verification():
    context = tls.tls_context()
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
