"""Host-only Secret Service bridge run under the distro's isolated Python."""

import sys
from importlib import import_module
from typing import Any


def main() -> None:
    try:
        gi: Any = import_module("gi")
        gi.require_version("Secret", "1")
        secret: Any = import_module("gi.repository.Secret")
    except (ImportError, ValueError):
        sys.exit("Install python3-gi and gir1.2-secret-1 for GitHub keyring access")

    schema = secret.Schema.new(
        "local.gh-auth.Token",
        secret.SchemaFlags.NONE,
        dict.fromkeys(("host", "profile"), secret.SchemaAttributeType.STRING),
    )
    action, profile = sys.argv[1:]
    attrs = {"host": "github.com", "profile": profile}
    if action == "status":
        items = secret.password_search_sync(
            schema, {"host": "github.com"}, secret.SearchFlags.ALL, None
        )
        for name in sorted({item.get_attributes()["profile"] for item in items}):
            print(name)
    elif action == "get" and not sys.stdout.isatty():
        token = secret.password_lookup_sync(schema, attrs, None)
        if not token:
            sys.exit("No accessible GitHub profile")
        sys.stdout.write(token)
    elif action == "put" and not sys.stdin.isatty():
        if not secret.password_store_sync(
            schema,
            attrs,
            secret.COLLECTION_DEFAULT,
            "gh-auth: " + profile,
            sys.stdin.read(),
            None,
        ):
            sys.exit("Could not save GitHub profile")
    elif action == "delete":
        if not secret.password_clear_sync(schema, attrs, None):
            sys.exit("No unlocked GitHub profile with that name")
    else:
        sys.exit("Invalid keyring request")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Check that your desktop keyring is available and unlocked")
