#!/usr/bin/env python3
"""Materialize the Teletext simulator configuration and matching fake codesigning data.

Reads build-system/fork_simulator_configuration.json, substitutes TELEGRAM_API_ID
and TELEGRAM_API_HASH from the environment when they are set, and writes:

  build-input/fork-simulator-configuration.json
  build-input/fork-fake-codesigning/{certs,profiles}

The committed template keeps the tokens TELEGRAM_API_ID / TELEGRAM_API_HASH so
real credentials never land in git. APP_CONFIG_API_ID is a numeric preprocessor
define, so an unset api_id becomes 0 for a compile-only check.

build-system/fake-codesigning profiles are bound to team C67CF9S4VU and bundle
ph.telegra.Telegraph. Make.py matches profiles by team_id.bundle_id, so this
script writes CMS-wrapped profiles for the fork configuration. Certificates are
copied from build-system/fake-codesigning/certs.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import uuid


PLACEHOLDER_API_ID = "TELEGRAM_API_ID"
PLACEHOLDER_API_HASH = "TELEGRAM_API_HASH"
FALLBACK_API_ID = "0"
FALLBACK_API_HASH = "0" * 32

PROFILE_SPECS = [
    ("Telegram", ""),
    ("Intents", ".SiriIntents"),
    ("NotificationContent", ".NotificationContent"),
    ("NotificationService", ".NotificationService"),
    ("Share", ".Share"),
    ("WatchApp", ".watchkitapp"),
    ("WatchExtension", ".watchkitapp.watchkitextension"),
    ("Widget", ".Widget"),
    ("BroadcastUpload", ".BroadcastUpload"),
]


def repo_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def load_template(path: str) -> dict:
    with open(path) as handle:
        return json.load(handle)


def resolve_api_credentials(configuration: dict) -> tuple[str, str, bool]:
    env_api_id = os.environ.get("TELEGRAM_API_ID", "").strip()
    env_api_hash = os.environ.get("TELEGRAM_API_HASH", "").strip()
    used_fallback = False

    api_id = env_api_id or str(configuration.get("api_id", "")).strip()
    api_hash = env_api_hash or str(configuration.get("api_hash", "")).strip()

    if api_id in ("", PLACEHOLDER_API_ID):
        api_id = FALLBACK_API_ID
        used_fallback = True
    if api_hash in ("", PLACEHOLDER_API_HASH):
        api_hash = FALLBACK_API_HASH
        used_fallback = True

    if not api_id.isdigit():
        raise SystemExit(
            "api_id must be numeric (APP_CONFIG_API_ID is a preprocessor integer). "
            "Set TELEGRAM_API_ID or put a numeric value in the generated configuration."
        )
    return api_id, api_hash, used_fallback


def write_generated_configuration(template: dict, destination: str, api_id: str, api_hash: str) -> dict:
    generated = {
        "bundle_id": template["bundle_id"],
        "app_name": template.get("app_name", "Teletext"),
        "api_id": api_id,
        "api_hash": api_hash,
        "team_id": template["team_id"],
        "is_internal_build": template["is_internal_build"],
        "is_appstore_build": template["is_appstore_build"],
        "appstore_id": template["appstore_id"],
        "app_specific_url_scheme": template["app_specific_url_scheme"],
        "premium_iap_product_id": template["premium_iap_product_id"],
        "enable_siri": template["enable_siri"],
        "enable_icloud": template["enable_icloud"],
    }
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    with open(destination, "w") as handle:
        json.dump(generated, handle, indent="\t")
        handle.write("\n")
    return generated


def run_openssl(arguments: list[str], input_bytes: bytes | None = None) -> bytes:
    process = subprocess.run(
        ["openssl", *arguments],
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if process.returncode != 0:
        raise SystemExit(
            "openssl {} failed:\n{}".format(
                " ".join(arguments),
                process.stderr.decode("utf-8", "replace"),
            )
        )
    return process.stdout


def generate_signing_identity(work_dir: str) -> tuple[str, str]:
    key_path = os.path.join(work_dir, "fork-fake-codesigning.key.pem")
    cert_path = os.path.join(work_dir, "fork-fake-codesigning.cert.pem")
    run_openssl(
        [
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-keyout",
            key_path,
            "-out",
            cert_path,
            "-days",
            "3650",
            "-nodes",
            "-subj",
            "/CN=Fork Fake Codesigning",
        ]
    )
    return cert_path, key_path


def profile_plist(team_id: str, bundle_id: str, suffix: str, display_name: str) -> bytes:
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    application_identifier = "{}.{}{}".format(team_id, bundle_id, suffix)
    payload = {
        "AppIDName": display_name,
        "ApplicationIdentifierPrefix": [team_id],
        "CreationDate": now,
        "DeveloperCertificates": [],
        "Entitlements": {
            "application-identifier": application_identifier,
            "aps-environment": "development",
            "com.apple.developer.team-identifier": team_id,
            "get-task-allow": True,
            "keychain-access-groups": ["{}.*".format(team_id), "com.apple.token"],
        },
        "ExpirationDate": now + datetime.timedelta(days=3650),
        "Name": "Fork Fake {}".format(display_name),
        "Platform": ["iOS"],
        "TeamIdentifier": [team_id],
        "TeamName": "Fork Fake Codesigning",
        "TimeToLive": 3650,
        "UUID": str(uuid.uuid4()),
        "Version": 1,
    }
    return plistlib.dumps(payload)


def sign_profile(plist_bytes: bytes, cert_path: str, key_path: str, destination: str) -> None:
    with tempfile.NamedTemporaryFile(delete=False) as plist_file:
        plist_file.write(plist_bytes)
        plist_path = plist_file.name
    try:
        der = run_openssl(
            [
                "smime",
                "-sign",
                "-binary",
                "-nodetach",
                "-in",
                plist_path,
                "-signer",
                cert_path,
                "-inkey",
                key_path,
                "-outform",
                "DER",
            ]
        )
    finally:
        os.unlink(plist_path)
    with open(destination, "wb") as handle:
        handle.write(der)

    extracted = run_openssl(
        ["smime", "-inform", "der", "-verify", "-noverify", "-in", destination]
    )
    parsed = plistlib.loads(extracted)
    if "aps-environment" not in parsed.get("Entitlements", {}):
        raise SystemExit("Generated profile {} is missing aps-environment".format(destination))


def write_fake_codesigning(root: str, destination: str, team_id: str, bundle_id: str) -> None:
    source_certs = os.path.join(root, "build-system", "fake-codesigning", "certs")
    certs_dir = os.path.join(destination, "certs")
    profiles_dir = os.path.join(destination, "profiles")
    if os.path.exists(destination):
        shutil.rmtree(destination)
    os.makedirs(certs_dir)
    os.makedirs(profiles_dir)

    for file_name in os.listdir(source_certs):
        source_path = os.path.join(source_certs, file_name)
        if os.path.isfile(source_path):
            shutil.copyfile(source_path, os.path.join(certs_dir, file_name))

    with tempfile.TemporaryDirectory() as work_dir:
        cert_path, key_path = generate_signing_identity(work_dir)
        for display_name, suffix in PROFILE_SPECS:
            destination_profile = os.path.join(profiles_dir, "{}.mobileprovision".format(display_name))
            sign_profile(
                profile_plist(team_id, bundle_id, suffix, display_name),
                cert_path,
                key_path,
                destination_profile,
            )


def parse_args() -> argparse.Namespace:
    root = repo_root()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--configurationPath",
        default=os.path.join(root, "build-system", "fork_simulator_configuration.json"),
        help="Fork configuration template.",
    )
    parser.add_argument(
        "--outputConfigurationPath",
        default=os.path.join(root, "build-input", "fork-simulator-configuration.json"),
        help="Generated configuration with api_id/api_hash filled in.",
    )
    parser.add_argument(
        "--codesigningOutputPath",
        default=os.path.join(root, "build-input", "fork-fake-codesigning"),
        help="Generated fake codesigning directory matching the fork bundle ID.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    root = repo_root()
    template = load_template(args.configurationPath)
    api_id, api_hash, used_fallback = resolve_api_credentials(template)
    generated = write_generated_configuration(
        template, args.outputConfigurationPath, api_id, api_hash
    )
    write_fake_codesigning(
        root,
        args.codesigningOutputPath,
        generated["team_id"],
        generated["bundle_id"],
    )

    print("Wrote {}".format(args.outputConfigurationPath))
    print("Wrote {}".format(args.codesigningOutputPath))
    print("bundle_id={}".format(generated["bundle_id"]))
    print("app_name={}".format(generated["app_name"]))
    print("team_id={}".format(generated["team_id"]))
    if used_fallback:
        print(
            "TELEGRAM_API_ID / TELEGRAM_API_HASH were not set; "
            "using compile-check placeholder values. The app will not log in."
        )
    else:
        print("Using TELEGRAM_API_ID / TELEGRAM_API_HASH from the environment.")


if __name__ == "__main__":
    sys.exit(main())
