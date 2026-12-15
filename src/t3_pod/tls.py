"""TLS for host-side HTTPS calls."""

import os
import ssl
from pathlib import Path

# uv's standalone Python looks for CAs where Debian keeps them; RHEL keeps them
# elsewhere, so its default context can come up empty.
BUNDLES = [
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/ssl/cert.pem",
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    "/etc/ssl/ca-bundle.pem",
]


def tls_context() -> ssl.SSLContext:
    """The default context, with the system CA bundle if it found none."""
    context = ssl.create_default_context()
    if (
        context.cert_store_stats()["x509_ca"] == 0
        and not os.getenv("SSL_CERT_FILE")
        and not os.getenv("SSL_CERT_DIR")
    ):
        for bundle in BUNDLES:
            if Path(bundle).is_file():
                context.load_verify_locations(cafile=bundle)
                break
    return context
