"""Host-only Secret Service bridge run under the distro's isolated Python."""

import hashlib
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
    if action in ("get-shared", "put-shared") and profile != "readonly":
        sys.exit("Only readonly can be shared")
    if action in ("put", "put-shared") and sys.stdin.isatty():
        sys.exit("Invalid keyring request")

    def consent_schema() -> Any:
        return secret.Schema.new(
            "local.t3-pod.ReadonlySharing",
            secret.SchemaFlags.NONE,
            {"destination": secret.SchemaAttributeType.STRING},
        )

    destination = {"destination": "github.com"}
    if profile == "readonly" and action in ("put", "put-shared", "delete"):
        # Clear first, even for same-token opt-out. A false return can
        # mean absent or locked. Refuse to proceed if any entry remains.
        consent = consent_schema()
        secret.password_clear_sync(consent, destination, None)
        if secret.password_search_sync(
            consent, destination, secret.SearchFlags.ALL, None
        ):
            sys.exit("Could not clear previous sharing consent")
    if action == "status":
        items = secret.password_search_sync(
            schema, {"host": "github.com"}, secret.SearchFlags.ALL, None
        )
        for name in sorted({item.get_attributes()["profile"] for item in items}):
            print(name)
    elif action in ("get", "get-shared") and not sys.stdout.isatty():
        token = secret.password_lookup_sync(schema, attrs, None)
        if not token:
            sys.exit("No accessible GitHub profile")
        if action == "get-shared":
            saved = secret.password_lookup_sync(consent_schema(), destination, None)
            if saved != hashlib.sha256(token.encode()).hexdigest():
                sys.exit("Token sharing disabled")
        sys.stdout.write(token)
    elif action in ("put", "put-shared"):
        token = sys.stdin.read()
        if not secret.password_store_sync(
            schema,
            attrs,
            secret.COLLECTION_DEFAULT,
            "gh-auth: " + profile,
            token,
            None,
        ):
            sys.exit("Could not save GitHub profile")
        if action == "put-shared" and not secret.password_store_sync(
            consent_schema(),
            destination,
            secret.COLLECTION_DEFAULT,
            "t3-pod: share readonly with workspaces",
            hashlib.sha256(token.encode()).hexdigest(),
            None,
        ):
            sys.exit("Saved GitHub profile but could not enable sharing")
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
