"""Build a reviewed, context-free developer stage with the dedicated tools."""

import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .runtime import IMAGE, Workspace, podman, workspace_image


def read_input(path: Path) -> str:
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f"Provide a regular, unlinked build input at {str(path)!r}")
    data = path.read_bytes()
    if not re.fullmatch(rb"[ -~\n]*", data):
        raise ValueError("Use printable ASCII and LF line endings in build inputs")
    return data.decode("ascii")


def unique_keys(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate devcontainer setting: {key!r}")
        result[key] = value
    return result


def developer_stage(project: Path) -> tuple[Path, str, list[str]]:
    config = read_input(project / ".devcontainer/t3-pod.json")
    expected = {"build": {"dockerfile": "../Dockerfile", "target": "developer"}}
    settings = json.loads(config, object_pairs_hook=unique_keys)
    if settings == {
        "build": {"dockerfile": "Dockerfile.t3-pod", "target": "developer"}
    }:
        source = project / ".devcontainer/Dockerfile.t3-pod"
    elif settings == expected:
        source = project / "Dockerfile"
    else:
        raise ValueError(
            "Remove hooks, runArgs (host network/devices), mounts and other "
            f"settings from .devcontainer/t3-pod.json. Use {json.dumps(expected)} "
            "or set dockerfile to Dockerfile.t3-pod."
        )
    recipe = read_input(source)
    # Emit a fresh instruction per logical line. Never pass through parser
    # directives, stage flags, build mounts or arbitrary Dockerfile syntax.
    lines = [
        line.strip()
        for line in recipe.replace("\\\n", "").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not lines or not re.fullmatch(
        rf"FROM ({re.escape(IMAGE)}|"
        r"localhost/t3-pod-base:[a-z0-9][a-z0-9_.-]{0,62}) AS developer",
        lines[0],
    ):
        raise ValueError(
            f"Use FROM {IMAGE} AS developer or a trusted local "
            "localhost/t3-pod-base:TAG derived from it. Preinstall dependencies "
            "in the base because project builds run offline."
        )
    for line in lines[1:]:
        if not re.match(r"RUN [a-zA-Z/]", line) or "<<" in line or line.endswith("\\"):
            raise ValueError(
                "Only simple shell RUN instructions supported after FROM. "
                "Remove flags, devices, mounts, networking and extra stages."
            )
    return source.relative_to(project), lines[0].split()[1], lines[1:]


def check_base(base_id: str) -> None:
    # Podman's OCI inspect view omits Docker ONBUILD instructions. These
    # execute during FROM and may fetch remote ADD sources outside RUN.
    if not re.fullmatch("[0-9a-f]{64}", base_id):
        raise ValueError("Expected a full local image ID")
    try:
        details = json.loads(
            subprocess.check_output(["buildah", "inspect", "--type", "image", base_id])
        )
        if details["FromImageID"] != base_id:
            raise ValueError
        triggers = details["Docker"]["config"]["OnBuild"]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise ValueError(
            "Cannot verify ONBUILD metadata. Check local Buildah and image storage."
        ) from None
    if triggers not in (None, []):
        raise ValueError("Use a base image without inherited ONBUILD instructions")


def build(workspace: Workspace, approved: str | None) -> int:
    source, base, instructions = developer_stage(workspace.project)
    base_id = workspace_image(base)
    check_base(base_id)
    # The dedicated image supplies the tools, policy and launcher. A local
    # extension must retain its layers. This checks compatibility, not trust.
    if base != IMAGE:

        def layers(image: str) -> list[str]:
            return json.loads(
                podman("image", "inspect", "-f", "{{json .RootFS.Layers}}", image)
            )

        required = layers(workspace_image(IMAGE))
        if not required or layers(base_id)[: len(required)] != required:
            raise ValueError(f"Rebuild {base} FROM the current {IMAGE}")
    recipe = "\n".join(
        [
            f"FROM {base_id} AS developer",
            "USER 0:0",
            *instructions,
            "USER 1000:1000",
            "WORKDIR /workspace",
            'ENTRYPOINT ["/usr/bin/tini","-g","--","/usr/local/bin/start"]',
            "",
        ]
    )
    digest = hashlib.sha256(recipe.encode()).hexdigest()
    if approved != digest:
        raise ValueError(
            f"Review the generated Containerfile for {source} (base {base}):\n"
            f"{recipe}"
            f"To trust this offline build repeat with --trust-stage {digest}"
        )
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        (Path(tmp) / "Containerfile").write_text(recipe)
        status = subprocess.call(
            [
                "podman",
                "build",
                "--isolation=rootless",
                "--pull=never",
                "--http-proxy=false",
                "--network=none",
                "--no-cache",
                "-t",
                workspace.development_image,
                tmp,
            ]
        )
        if status == 0:
            workspace_image(workspace.development_image)
        return status
