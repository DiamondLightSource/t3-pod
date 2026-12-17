import json
import subprocess
from pathlib import Path

import pytest

from t3_pod.devcontainer import node
from t3_pod.image.provider_auth import STOCK, patch
from t3_pod.runtime import ROOT


def install(arch: str, failure: str = "") -> subprocess.CompletedProcess[str]:
    # Exercise the build script offline, stopping before filesystem changes.
    return subprocess.run(
        [
            "sh",
            "-c",
            """
        dpkg() { echo "$arch"; }
        curl() { echo "$4"; test "$failure" != download; }
        sha256sum() { cat; test "$failure" != checksum; }
        mkdir() { exit 0; }
        . "$1"
        """,
            "sh",
            ROOT / "t3_pod/image/install-tools",
        ],
        env={"arch": arch, "failure": failure},
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    "arch,platform,cpu,pins",
    [
        ("amd64", "x64", "x86_64", ("f1ba7ef3", "5723c51c", "b76dfbed", "63401333")),
        ("arm64", "arm64", "aarch64", ("44663d58", "708fa553", "da5e5a2b", "9f89b7ef")),
    ],
)
def test_assets(arch: str, platform: str, cpu: str, pins: tuple[str, ...]):
    result = install(arch)
    result.check_returncode()
    lines = result.stdout.splitlines()
    t3, first, codex, second, claude, third, chrome, fourth, *shell = lines
    assert t3.endswith(f"/t3-0.1.16-linux-{platform}.tar.gz")
    assert codex.endswith(f"/codex-package-{cpu}-unknown-linux-musl.tar.gz")
    assert claude.endswith(f"/linux-{platform}/claude")
    name = {"amd64": "linux64", "arm64": "linux-arm64"}[arch]
    assert chrome.endswith(f"/{name}/chrome-headless-shell-{name}.zip")
    for line, pin in zip((first, second, third, fourth), pins, strict=True):
        assert line.startswith(pin)
        assert len(line.split()[0]) == 64
    omz, fifth, defaults, sixth = shell
    assert "/ohmyzsh/archive/" in omz and "/ubuntu-devcontainer/archive/" in defaults
    for line in (fifth, sixth):
        assert len(line.split()[0]) == 64


def test_unsupported_architecture():
    result = install("riscv64")
    assert result.returncode and not result.stdout
    assert "Unsupported image architecture: riscv64" in result.stderr


def test_missing_asset():
    result = install("arm64", "download")
    assert result.returncode
    assert "Cannot download arm64 asset" in result.stderr
    assert "t3-0.1.16-linux-arm64.tar.gz" in result.stderr


def test_bad_checksum():
    result = install("arm64", "checksum")
    assert result.returncode
    assert "codex" not in result.stdout


def test_t3_proxy_in_dedicated_image():
    script = (ROOT / "t3_pod/image/start").read_text()
    assert "export NODE_USE_ENV_PROXY=1\nexec t3 --no-browser" in script


def test_provider_auth(tmp_path: Path):
    assets = tmp_path / "assets"
    assets.mkdir()
    bundle = assets / "AddProviderInstanceDialog-BxkObeRg.js"
    index = tmp_path / "index.html"
    index.write_text('<head><script type="module"></script></head>')
    bundle.write_text(
        "function Mn(e){return jn(e)?`server`:`client`}"
        "var Nn=e=>!e||window.desktopBridge!==void 0;"
        "export{Mn as p,Nn};"
    )
    patch(tmp_path)
    head, module = index.read_text().split('<script type="module">')
    assert module == "</script></head>"
    imports = json.loads(head.split('type="importmap">')[1].split("</script>")[0])
    url = f"/assets/{bundle.name}"
    assert imports == {"imports": {url: url + "?t3-pod-auth=1"}}
    subprocess.run(
        [node(), "--input-type=module"],
        input=bundle.read_text()
        + """
        import assert from "node:assert/strict";
        for (const local of [true, false]) {
            assert.equal(Mn(local), "client");
            assert.equal(Nn(local), true);
        }
        """,
        text=True,
        check=True,
    )


@pytest.mark.parametrize("count", [0, 2])
def test_unexpected_provider_bundle_fails_build(tmp_path: Path, count: int):
    bundle = tmp_path / "assets/AddProviderInstanceDialog-BxkObeRg.js"
    bundle.parent.mkdir()
    bundle.write_text(STOCK * count)
    index = tmp_path / "index.html"
    index.write_text("<head>")
    with pytest.raises(ValueError, match="Review provider"):
        patch(tmp_path)
    assert index.read_text() == "<head>"
    assert bundle.read_text() == STOCK * count
