"""Wadjet Tech — Pre-arrival care coordination powered by CALL-E."""

__version__ = "0.1.0"

import os

# Read existing Render secrets in place during the deployment migration.
for _key in (
    "ADMIN_SETUP",
    "VAULT_KEY",
    "DATABASE_URL",
    "DEMO_NUMBER",
    "ACCOUNTS",
    "OUTBOUND",
    "PUBLIC_PAGE",
    "WEB_AI",
    "STAFF_ORIGIN",
):
    if "MEDICALL_" + _key in os.environ:
        os.environ.setdefault("WADJET_" + _key, os.environ["MEDICALL_" + _key])
