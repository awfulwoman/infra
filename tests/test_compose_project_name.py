"""Compose project names must not read the host-wide composition_name.

composition_name is deliberately overridable per host (agatha pins it to
hermes-jarvis to keep its deployed identity through the rename). But every
role on a host sees that override - so a composition whose compose template
renders `name: "{{ composition_name }}"` gets re-pathed onto someone else's
project: on agatha that rendered "hermes-jarvis" as the syncthing project,
and the next compose up hit a container-name conflict while planning to stop
the live hermes container as an "orphan". These two compositions pin their
project name to the composition itself; hermes keeps the host-overridable
name (its rename contract depends on it).
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# role -> the compose project name it must pin
PINNED_PROJECT_NAMES = {
    "composition-syncthing": "syncthing",
    "composition-reverseproxy": "reverseproxy",
}


def compose_template(role: str) -> str:
    return (REPO / "roles" / role / "templates" / "docker-compose.yaml.j2").read_text()


def compose_tasks(role: str) -> str:
    return (REPO / "roles" / role / "tasks" / "main.yaml").read_text()


def test_pinned_compositions_do_not_inherit_composition_name():
    for role, project in PINNED_PROJECT_NAMES.items():
        match = re.search(r'^name: "?([^"{\n]+)"?', compose_template(role), re.M)
        assert match, f"{role}: no top-level compose name"
        assert match.group(1) == project, (
            f"{role}: compose project name must be pinned to {project!r}, "
            f"not {{ composition_name }} (host-var identity pins leak across roles)"
        )


def test_pinned_compositions_start_the_pinned_project():
    for role, project in PINNED_PROJECT_NAMES.items():
        start = re.search(
            r"- name: Start Docker Compose project.*?project_name: \"?([^\"\n]+)",
            compose_tasks(role),
            re.S,
        )
        assert start, f"{role}: Start Docker Compose project must pin project_name"
        assert start.group(1) == project


def test_hermes_keeps_the_host_overridable_name():
    """Agatha's hermes-jarvis rename pin works via composition_name."""
    assert "{{ composition_name }}" in compose_template("composition-hermes")
