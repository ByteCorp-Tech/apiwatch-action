#!/usr/bin/env python3
"""Fetch, verify and run the oxpecker analyser.

This file is deliberately the public half. A customer is about to execute code we
served, inside a runner that has their source checked out, so they are entitled to
read exactly what decides whether that happens. Nothing here is secret; the analyser
it fetches is the closed part.

Three things are checked before anything executes, and any one failing aborts:

  1. the manifest carries a valid Ed25519 signature from the pinned public key
  2. the version in that manifest is the one this action asked for
  3. the downloaded bytes hash to what the signed manifest says

(1) stops a swapped artifact, (2) stops an old one being replayed, and (3) stops
tampering in transit. Verification happens here rather than inside the artifact,
because code cannot vouch for itself.
"""

import base64
import hashlib
import json
import os
import subprocess
import sys
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def fail(message: str) -> "NoReturn":  # noqa: F821
    print(f"::error title=oxpecker::{message}", file=sys.stderr)
    sys.exit(1)


def unb64(value: str) -> bytes:
    """Unpadded base64url, matching how the publisher emits keys and signatures."""
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def get(url: str, token: str) -> bytes:
    request = urllib.request.Request(url)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
            return response.read()
    except Exception as exc:
        fail(f"cannot reach {url}: {exc}")


# Fields carried alongside the signature rather than covered by it. key_id is
# excluded so a key can be identified without changing what was signed.
NOT_SIGNED = ("signature", "key_id")


def signing_payload(manifest: dict) -> bytes:
    """Canonical bytes the signature covers: the manifest minus the unsigned fields.

    This must match the publisher exactly, byte for byte. It is reimplemented here
    rather than imported because this file has to decide whether to trust the
    artifact *before* downloading it, so it cannot use code from inside it.

    Two implementations of one wire format is a drift risk, and it has already bitten
    once: the first version used compact separators and excluded only "signature",
    which made every consumer fail closed against a perfectly good release. A test in
    the analyser's own suite now asserts these two produce identical bytes, so the
    format cannot change on one side alone.
    """
    body = {k: v for k, v in manifest.items() if k not in NOT_SIGNED}
    return json.dumps(body, indent=1, sort_keys=True).encode("utf-8")


def main() -> int:
    registry = os.environ["APIWATCH_REGISTRY"].rstrip("/")
    token = os.environ.get("APIWATCH_REGISTRY_TOKEN", "")
    key = os.environ.get("APIWATCH_REGISTRY_KEY", "")
    want_version = os.environ.get("APIWATCH_VERSION", "")

    if not key:
        fail("APIWATCH_REGISTRY_KEY is not set. Without a pinned key there is no way "
             "to tell our artifact from anyone else's, so this refuses to run rather "
             "than executing unverified code in your CI.")

    manifest = json.loads(get(f"{registry}/dist/latest.json", token))

    try:
        Ed25519PublicKey.from_public_bytes(unb64(key)).verify(
            unb64(manifest["signature"]), signing_payload(manifest))
    except (InvalidSignature, KeyError, ValueError) as exc:
        fail(f"artifact manifest does not verify against the pinned key: {exc}")

    version = manifest["version"]
    if want_version and version != want_version:
        fail(f"registry offered version {version}, this action pinned {want_version}. "
             f"Refusing a possible rollback.")

    blob = get(f"{registry}/dist/{version}/{manifest['artifact']}", token)
    got = hashlib.sha256(blob).hexdigest()
    if got != manifest["sha256"]:
        fail(f"downloaded artifact does not match its signed manifest: expected "
             f"{manifest['sha256'][:12]}, got {got[:12]}")

    path = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "oxpecker.pyz")
    with open(path, "wb") as handle:
        handle.write(blob)
    print(f"oxpecker {version} verified ({got[:12]}) and ready")

    return subprocess.call([sys.executable, path, *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
