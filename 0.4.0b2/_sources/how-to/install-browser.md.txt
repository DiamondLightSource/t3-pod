# Install Chrome or Chromium

The T3 window needs Chrome, Chromium or Microsoft Edge on the host. t3-pod uses
the first it finds on your `PATH`.

(browser-home-install)=
## In your home folder

No administrator rights needed. Playwright downloads a Chromium build:

```bash
uvx playwright install chromium
mkdir -p ~/.local/bin
ln -sf "$(ls -dv ~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome | tail -1)" \
    ~/.local/bin/chromium
```

`~/.local/bin` must be on your `PATH`, as it is after `uv tool update-shell`.
It doesn't update itself. Run the same commands now and then to get a newer
build. If it fails to start, the host is missing a library that only an
administrator can install.

## System-wide

**Ubuntu or Debian:** Ubuntu's `chromium` package is a snap, so install
Google Chrome instead. Download the `.deb` from
[google.com/chrome](https://www.google.com/chrome/), then:

```bash
sudo apt install ./google-chrome-stable_current_amd64.deb
```

**Fedora:**

```bash
sudo dnf install chromium
```

**Rocky or Alma 8 or 9:** Chromium comes from
[EPEL](https://docs.fedoraproject.org/en-US/epel/):

```bash
sudo dnf install epel-release
sudo dnf install chromium
```

**RHEL 8 or 9:** enable EPEL as in
[Red Hat's instructions](https://www.redhat.com/en/blog/install-epel-linux),
then `sudo dnf install chromium`.

Snap and Flatpak builds haven't been tested. t3-pod runs the browser in its own
network namespace, which their confinement may block.

## Choose a browser

Set `T3_POD_BROWSER` to its command, such as
`export T3_POD_BROWSER=chromium-browser`.

Without a browser, `t3-pod shell`, `t3-pod claude` and `t3-pod codex` still
work in a terminal.
