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
# The second group is for T3's preview browser: Chrome's libraries and a font.
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git python3 python3-venv ripgrep socat tini zsh zstd \
    fontconfig fonts-liberation libasound2t64 libatk-bridge2.0-0t64 \
    libatk1.0-0t64 libatspi2.0-0t64 libdbus-1-3 libgbm1 libnss3 libx11-6 \
    libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 \
    libxrandr2 \
    && rm -rf /var/lib/apt/lists/*
# The Xpra server behind t3-display and t3-pod display, from xpra.org: Ubuntu's
# own is far older. The repository goes again so that apt in the pod uses only
# Ubuntu's archives. xpra.asc is xpra.org's signing key, fingerprint
# B4993B57323148E37977E5D873254CAD17978FAF. Its postinst makes a TLS key
# that every pod would share; t3-display uses plain TCP on loopback, so it goes.
COPY ${IMAGE_DIR}/xpra.asc /tmp/xpra.asc
RUN printf '%s\n' 'Types: deb' 'URIs: https://xpra.org' 'Suites: resolute' \
    'Components: main' 'Signed-By: /tmp/xpra.asc' \
    > /etc/apt/sources.list.d/xpra.sources \
    && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y \
    --no-install-recommends xpra-common=6.5.6-r0-1 xpra-server=6.5.6-r0-1 \
    xpra-x11=6.5.6-r0-1 \
    && rm -rf /var/lib/apt/lists/* /etc/apt/sources.list.d/xpra.sources /tmp/xpra.asc \
    /etc/xpra/cert.pem /etc/xpra/key.pem /etc/xpra/ssl-cert.pem
COPY ${IMAGE_DIR}/xpra.conf /etc/xpra/conf.d/99-t3-pod.conf
# t3-display's Xpra server. The host's view of it needs t3-pod display.
ENV DISPLAY=:100
COPY ${IMAGE_DIR}/install-tools /tmp/install-tools
RUN sh /tmp/install-tools && rm /tmp/install-tools
COPY ${IMAGE_DIR}/provider_auth.py /tmp/provider_auth.py
RUN python3 /tmp/provider_auth.py && rm /tmp/provider_auth.py
# Outside /usr/local/bin, which devcontainers put ahead of their own uv.
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /uvx /opt/uv/
ENV PATH=/opt/t3:/opt/codex/bin:/opt/uv:/usr/local/bin:/usr/bin:/bin
# uv resolves this against the project root, tox against the current folder.
# Either way the host's own .venv and .tox stay untouched.
ENV UV_PROJECT_ENVIRONMENT=.venv-pod TOX_WORK_DIR=.tox-pod
RUN t3 --version && codex --version && claude --version && uv --version
COPY --chmod=0755 ${IMAGE_DIR}/gh-auth /usr/local/bin/gh-auth
COPY --chmod=0755 ${IMAGE_DIR}/glab /usr/local/bin/glab
RUN ln -s gh-auth /usr/local/bin/gh
COPY ${IMAGE_DIR}/policy.json /etc/t3code/policy.json
COPY --chmod=0755 ${IMAGE_DIR}/verify-sandbox ${IMAGE_DIR}/start ${IMAGE_DIR}/t3-browser \
    ${IMAGE_DIR}/t3-display /usr/local/bin/
RUN t3-browser --version
COPY ${IMAGE_DIR}/SKILL.md /etc/codex/skills/verify-sandbox/SKILL.md
COPY ${IMAGE_DIR}/gh-auth.md /etc/codex/skills/gh-auth/SKILL.md
COPY ${IMAGE_DIR}/t3-pod.md /etc/codex/skills/t3-pod/SKILL.md
RUN mkdir -p /root/.user-terminal-config /etc/claude-code/.claude && ln -s /etc/codex/skills /etc/claude-code/.claude/skills && ln -s /root/.claude /root/.codex /root/.claude.json /root/.user-terminal-config/
# Mounted inside /root, which the preview browser's uid 1000 cannot enter.
RUN ln -s /root/.user-terminal-config /user-terminal-config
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
