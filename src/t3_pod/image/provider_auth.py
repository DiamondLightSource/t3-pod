"""Select T3 0.1.16's remote sign-in UI in the confined browser at build time."""

import json
from pathlib import Path

# Mn selects Claude/Codex callbackMode (also imported by welcome). Nn selects
# both direct ChatGPT's callbackMode and its visible redirect URL form.
STOCK = (
    "function Mn(e){return jn(e)?`server`:`client`}"
    "var Nn=e=>!e||window.desktopBridge!==void 0;"
)
REMOTE = "function Mn(e){return `client`}var Nn=e=>true;"


def patch(client: Path) -> None:
    bundle = client / "assets/AddProviderInstanceDialog-BxkObeRg.js"
    index = client / "index.html"
    script = bundle.read_text()
    html = index.read_text()
    head = "<head>"
    if script.count(STOCK) != 1 or html.count(head) != 1 or "importmap" in html:
        raise ValueError("Review provider sign-in selectors for this T3 build")

    # T3 serves hashed assets as immutable. Remap even imports from cached
    # modules via the uncached HTML, without clearing an existing profile.
    url = "/" + bundle.relative_to(client).as_posix()
    mapping = json.dumps({"imports": {url: url + "?t3-pod-auth=1"}})
    bundle.write_text(script.replace(STOCK, REMOTE))
    index.write_text(
        html.replace(head, f'{head}\n    <script type="importmap">{mapping}</script>')
    )


if __name__ == "__main__":
    patch(Path("/opt/t3/client"))
