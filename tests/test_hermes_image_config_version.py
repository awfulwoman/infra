"""An image bump must re-check the config schema version the role renders.

Hermes migrates and re-stamps config.yaml's `_config_version` when the file is older than the image
expects, and the next play then renders the old number again and restarts Hermes. The version is
read from the image (see the comment above it in defaults/main.yaml), which CI cannot do, so this
pins the next best thing: the tag the number was verified against must be the tag being deployed.
A Renovate bump of the image fails here until someone re-verifies the number and updates the marker.
"""

import re
from pathlib import Path

import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/composition-hermes"
DEFAULTS_TEXT = (ROLE / "defaults/main.yaml").read_text()
COMPOSE = (ROLE / "templates/docker-compose.yaml.j2").read_text()


def test_the_config_version_was_verified_against_the_deployed_image():
    image = re.search(r"image:\s*nousresearch/hermes-agent:(v[0-9][0-9.]*)", COMPOSE)
    marker = re.search(r"^# hermes-image-verified: (v[0-9][0-9.]*)$", DEFAULTS_TEXT, re.M)
    assert image and marker, "compose image tag or the hermes-image-verified marker is missing"
    assert marker.group(1) == image.group(1), (
        f"the image is {image.group(1)} but composition_hermes_config_version was verified against "
        f"{marker.group(1)}: read DEFAULT_CONFIG['_config_version'] from the new image (command in "
        "defaults/main.yaml), update the number and the marker together"
    )


def test_the_config_version_is_a_plain_integer():
    version = yaml.safe_load(DEFAULTS_TEXT)["composition_hermes_config_version"]
    assert isinstance(version, int) and version > 12
