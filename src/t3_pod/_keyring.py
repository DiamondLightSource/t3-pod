"""Host-only Secret Service bridge run under the distro's isolated Python.

Keep this file compatible with Python 3.6, the system Python on RHEL 8.
"""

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
        sys.exit(
            "Install python3-gi and gir1.2-secret-1 (on RHEL, python3-gobject "
            "and libsecret) for forge keyring access"
        )

    action, profile, *gitlab = sys.argv[1:]
    host = gitlab[0] if gitlab else "github.com"
    client = "glab" if gitlab else "gh"
    schema = secret.Schema.new(
        f"local.{client}-auth.Token",
        secret.SchemaFlags.NONE,
        dict.fromkeys(("host", "profile"), secret.SchemaAttributeType.STRING),
    )
    attrs = {"host": host, "profile": profile}

    def search(kind: Any, attributes: Any) -> Any:
        # RHEL 8 has libsecret 0.18, without password_search_sync.
        service = secret.Service.get_sync(secret.ServiceFlags.NONE, None)
        return service.search_sync(kind, attributes, secret.SearchFlags.ALL, None)

    github_readonly = not gitlab and profile == "readonly"
    if action in ("get-shared", "put-shared") and not github_readonly:
        sys.exit("Only readonly on GitHub can be shared")
    if action in ("put", "put-shared") and sys.stdin.isatty():
        sys.exit("Invalid keyring request")

    def consent_schema() -> Any:
        return secret.Schema.new(
            "local.t3-pod.ReadonlySharing",
            secret.SchemaFlags.NONE,
            {"destination": secret.SchemaAttributeType.STRING},
        )

    destination = {"destination": "github.com"}
    if github_readonly and action in ("put", "put-shared", "delete"):
        # Clear first, even for same-token opt-out. A false return can
        # mean absent or locked. Refuse to proceed if any entry remains.
        consent = consent_schema()
        secret.password_clear_sync(consent, destination, None)
        if search(consent, destination):
            sys.exit("Could not clear previous sharing consent")
    if action == "status":
        items = search(schema, {"host": host})
        for name in sorted({item.get_attributes()["profile"] for item in items}):
            print(name)
    elif action in ("get", "get-shared") and not sys.stdout.isatty():
        token = secret.password_lookup_sync(schema, attrs, None)
        if not token:
            sys.exit("No accessible forge profile")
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
            f"glab-auth: {host} {profile}" if gitlab else "gh-auth: " + profile,
            token,
            None,
        ):
            sys.exit(
                "Could not save GitLab profile"
                if gitlab
                else "Could not save GitHub profile"
            )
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
            sys.exit("No unlocked forge profile with that name")
    else:
        sys.exit("Invalid keyring request")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(
            "Check that your desktop keyring is available and unlocked "
            f"({type(error).__name__}: {error})"
        )
