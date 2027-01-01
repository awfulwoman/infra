"""The write sandbox must cover every bind mount the compose template adds.

The image bakes HERMES_WRITE_SAFE_ROOT=/opt/data (Dockerfile ENV), and the
role never set the variable: on hosts with the optional /opt/share and
/opt/work mounts, every file-tool write outside /opt/data failed with
"Write denied: ... is outside HERMES_WRITE_SAFE_ROOT" while cron jobs
reported ok without writing anything (upstream issue #49535; v1.0.8's
agent/file_safety.py splits the value on ':' since the fix merged
2026-06-26). The env-file template therefore derives the roots from the
same conditionals docker-compose.yaml.j2 uses to mount the volumes - these
pins keep the two templates in step so a new mount cannot ship without its
safe root.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ENV_TEMPLATE = REPO / "roles/composition-hermes/templates/environment_vars.j2"
COMPOSE_TEMPLATE = REPO / "roles/composition-hermes/templates/docker-compose.yaml.j2"


def safe_root_line() -> str:
    matches = re.findall(r"^HERMES_WRITE_SAFE_ROOT=(.*)$", ENV_TEMPLATE.read_text(), re.M)
    assert len(matches) == 1, f"HERMES_WRITE_SAFE_ROOT must appear exactly once: {matches}"
    return matches[0]


def test_data_root_is_always_first():
    """/opt/data is the one unconditional mount; it must never be gated."""
    assert safe_root_line().startswith("/opt/data"), "the data root must be unconditional"


def test_optional_mounts_ride_the_same_gates_as_the_volumes():
    """Each optional root must sit behind the exact gate that mounts it."""
    line = safe_root_line()
    for gate, root in (
        ("composition_hermes_share_dir", "/opt/share"),
        ("composition_hermes_work_dir", "/opt/work"),
        ("composition_hermes_obsidian_vault_dir", "/opt/obsidian/charlie"),
    ):
        fragment = "{% if " + gate + " | length > 0 %}:" + root + "{% endif %}"
        assert fragment in line, f"the {root} root must ride the {gate} gate"


def test_mount_paths_match_the_compose_volumes():
    """The container paths must be identical in both templates."""
    compose = COMPOSE_TEMPLATE.read_text()
    for gate, root in (
        ("composition_hermes_share_dir", "/opt/share"),
        ("composition_hermes_work_dir", "/opt/work"),
        ("composition_hermes_obsidian_vault_dir", "/opt/obsidian/charlie"),
    ):
        volume = '"{{ ' + gate + ' }}:' + root + '"'
        assert volume in compose, f"compose must bind-mount {gate} at {root}"
