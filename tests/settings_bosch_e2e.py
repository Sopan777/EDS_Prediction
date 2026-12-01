"""Test-only settings for tests/e2e_bosch_server.py: the Bosch profile with the loopback mock issuer.

The production profile insists on an HTTPS issuer; this module changes only that value, after the
profile has validated everything else, and is never used outside the end-to-end check."""
import os

os.environ.setdefault("BOSCH_OIDC_ISSUER", "https://placeholder.example.test/tenant")  # passes the HTTPS check
from config.settings_bosch import *  # noqa: F401,F403,E402

OIDC_ISSUER = "http://127.0.0.1:8899/tenant"
