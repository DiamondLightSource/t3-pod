# The devcontainer should use the developer target and run as root with podman
# or docker with user namespaces.
FROM ghcr.io/diamondlightsource/ubuntu-devcontainer:resolute AS developer

# Add any system dependencies for the developer/build environment here
RUN apt-get update -y && apt-get install -y --no-install-recommends \
    graphviz \
    && apt-get dist-clean

# The runtime stage is the t3-pod workspace image that CI publishes to GHCR.
# src/t3_pod/image/Containerfile links to this file so that t3-pod build uses
# the same recipe, with IMAGE_DIR=. and the image folder as the build context.
FROM docker.io/library/ubuntu:26.04 AS runtime
ARG IMAGE_DIR=src/t3_pod/image
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git python3 python3-venv ripgrep socat tini zsh zstd \
    && rm -rf /var/lib/apt/lists/*
COPY ${IMAGE_DIR}/install-tools /tmp/install-tools
RUN sh /tmp/install-tools && rm /tmp/install-tools
COPY ${IMAGE_DIR}/provider_auth.py /tmp/provider_auth.py
RUN python3 /tmp/provider_auth.py && rm /tmp/provider_auth.py
ENV PATH=/opt/t3:/opt/codex/bin:/usr/local/bin:/usr/bin:/bin
RUN t3 --version && codex --version && claude --version
COPY --chmod=0755 ${IMAGE_DIR}/gh-auth /usr/local/bin/gh-auth
COPY --chmod=0755 ${IMAGE_DIR}/glab /usr/local/bin/glab
RUN ln -s gh-auth /usr/local/bin/gh
COPY ${IMAGE_DIR}/policy.json /etc/t3code/policy.json
COPY --chmod=0755 ${IMAGE_DIR}/verify-sandbox ${IMAGE_DIR}/start /usr/local/bin/
COPY ${IMAGE_DIR}/SKILL.md /etc/codex/skills/verify-sandbox/SKILL.md
COPY ${IMAGE_DIR}/gh-auth.md /etc/codex/skills/gh-auth/SKILL.md
RUN mkdir -p /user-terminal-config /etc/claude-code/.claude && ln -s /etc/codex/skills /etc/claude-code/.claude/skills && ln -s /root/.claude /root/.codex /root/.claude.json /user-terminal-config/
RUN /usr/sbin/usermod -G "" -d /root ubuntu
ENV HOME=/root
# Without a UTF-8 locale, bash misplaces the cursor after accented text.
ENV LANG=C.UTF-8
# As in ubuntu-devcontainer. start selects zsh for users with a zshrc.
ENV USER_TERMINAL_CONFIG=/user-terminal-config SHELL=/bin/bash
USER 1000:1000
WORKDIR /workspaces
ENTRYPOINT ["/usr/bin/tini","-g","--","/usr/local/bin/start"]
LABEL org.opencontainers.image.source="https://github.com/DiamondLightSource/t3-pod"
