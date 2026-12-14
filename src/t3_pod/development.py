"""Build a reviewed, context-free developer stage with the dedicated tools."""

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .runtime import IMAGE, Workspace, podman

ASSETS = Path(__file__).with_name("image")


def read_input(path: Path) -> str:
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError(f"Provide a regular, unlinked build input at {path}")
    return path.read_text(encoding="utf-8")


def unique_keys(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate devcontainer setting: {key!r}")
        result[key] = value
    return result


def developer_stage(project: Path) -> str:
    config = read_input(project / ".devcontainer/t3-pod.json")
    expected = {"build": {"dockerfile": "../Dockerfile", "target": "developer"}}
    if json.loads(config, object_pairs_hook=unique_keys) != expected:
        raise ValueError(
            "Remove hooks, runArgs (host network/devices), mounts and other "
            f"settings from .devcontainer/t3-pod.json. Use only {json.dumps(expected)}"
        )
    recipe = read_input(project / "Dockerfile")
    # Emit a fresh instruction per logical line. Never pass through parser
    # directives, stage flags, build mounts or arbitrary Dockerfile syntax.
    lines = [
        line.strip()
        for line in recipe.replace("\\\n", "").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not lines or not re.fullmatch(
        r"FROM (ghcr\.io/diamondlightsource/ubuntu-devcontainer:resolute|"
        r"docker\.io/library/ubuntu:26\.04) AS developer",
        lines[0],
    ):
        raise ValueError("Use a single Ubuntu 26.04 FROM ... AS developer stage")
    for line in lines[1:]:
        if (
            not re.match(r"RUN [a-zA-Z/]", line)
            or "<<" in line
            or line.endswith("\\")
            or "\x00" in line
        ):
            raise ValueError(
                "Only simple shell RUN instructions supported after FROM. "
                "Remove flags, devices, mounts, networking and extra stages."
            )
    return "\n".join(lines) + "\n"


def build(workspace: Workspace, network: bool, approved: str | None) -> int:
    stage = developer_stage(workspace.project)
    base = stage.split()[1]
    base_id = podman("image", "inspect", "-f", "{{.Id}}", base)
    tools = podman("image", "inspect", "-f", "{{.Id}}", IMAGE)
    stage = stage.replace(base, base_id, 1)
    mode = "--network=private" if network else "--network=none"
    digest = hashlib.sha256(f"{mode}\n{tools}\n{stage}".encode()).hexdigest()
    if approved != digest:
        raise ValueError(
            f"Review Dockerfile, {base} ({base_id}), tools ({tools}) and {mode}. "
            f"To trust this code repeat with --trust-stage {digest}"
        )
    template = (ASSETS / "Containerfile").read_text()
    packages = template[template.index("RUN apt-get") : template.index("RUN set -eu")]
    runtime = template[template.index("ENV PATH=") :]
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        context = Path(tmp) / "image"
        context.mkdir()
        for name in (
            "gh-auth",
            "policy.json",
            "verify-sandbox",
            "start",
            "SKILL.md",
            "gh-auth.md",
        ):
            shutil.copy(ASSETS / name, context / name)
        (context / "Containerfile").write_text(
            f"FROM {tools} AS tools\n"
            + stage
            + packages
            + "COPY --from=tools /opt/t3 /opt/t3\n"
            "COPY --from=tools /opt/codex /opt/codex\n"
            "COPY --from=tools /usr/local/bin/claude /usr/local/bin/claude\n"
            "RUN claude --version\n" + runtime
        )
        return subprocess.call(
            [
                "podman",
                "build",
                "--pull=never",
                "--http-proxy=false",
                mode,
                "-t",
                workspace.development_image,
                str(context),
            ]
        )
