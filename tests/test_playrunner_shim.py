"""Tests for the playrunner client shim template (composition-hermes-jarvis).

The template's only Jinja interpolation is the ``{{ ansible_managed }}``
comment; everything else is literal shell, so the tests render by
neutralizing that line and executing the result. CI has no bash-visible
controller, so the exec fallback is exercised against a throwaway env file
with dummy credentials and a no-op command.

Dummy credentials in this file are placeholders by design - they must never
be replaced with real controller secrets.
"""
import os
import pathlib
import subprocess

TEMPLATE = (
    pathlib.Path(__file__).resolve().parents[1]
    / "roles"
    / "composition-hermes-jarvis"
    / "templates"
    / "playrunner-shim.sh.j2"
)
SHIM_ENV_LINE = "ENV_FILE=/opt/data/.playrunner.env"
MANAGED_LINE = "{{ ansible_managed }}"

FAKE_API = "http://127.0.0.1:1"
FAKE_TOKEN = "dummy-token-not-a-secret"


def _render_script(tmp_path, env_file=None):
    """Render the template as plain bash; optionally re-point ENV_FILE."""
    raw = TEMPLATE.read_text()
    assert MANAGED_LINE in raw, "template layout drifted; update these tests"
    assert SHIM_ENV_LINE in raw, "template layout drifted; update these tests"
    script = raw.replace(MANAGED_LINE, "# test-rendered by pytest")
    if env_file is not None:
        script = script.replace(SHIM_ENV_LINE, f"ENV_FILE={env_file}")
    path = tmp_path / "playrunner.sh"
    path.write_text(script)
    return path


def _env_without_playrunner_vars():
    env = dict(os.environ)
    env.pop("PLAYRUNNER_API", None)
    env.pop("PLAYRUNNER_TOKEN", None)
    return env


def _run(script, *args, env=None):
    return subprocess.run(
        ["bash", str(script), *args],
        capture_output=True,
        text=True,
        timeout=30,
        env=env if env is not None else _env_without_playrunner_vars(),
    )


def test_template_exists_and_stays_shell_clean(tmp_path):
    script = _render_script(tmp_path)
    proc = subprocess.run(
        ["bash", "-n", str(script)], capture_output=True, text=True, timeout=30
    )
    assert proc.returncode == 0, proc.stderr


def test_help_written_to_stdout_exit_zero(tmp_path):
    # No env file at all: help must not depend on one.
    script = _render_script(tmp_path, env_file=str(tmp_path / "absent.env"))
    for arg in ("--help", "-h", "help"):
        proc = _run(script, arg)
        assert proc.returncode == 0, (arg, proc.stderr)
        assert proc.stdout.startswith("usage: playrunner"), (arg, proc.stdout)
        assert proc.stderr == "", (arg, proc.stderr)


def test_help_contents_cover_the_card_contract(tmp_path):
    script = _render_script(tmp_path, env_file=str(tmp_path / "absent.env"))
    proc = _run(script, "--help")
    for needle in (
        "/healthz",  # health is /healthz, not /api/v1/health
        "/openapi.json",
        "/api/v1/playbooks",
        "/api/v1/playbooks/{path}",
        "/api/v1/runs/{id}",
        "idempotency_key",  # retry suffixing contract (-a, -b, -c)
        "FAILED! =>",  # failure cause lives in /log, first match wins
        "PLAYRUNNER_API",
        "PLAYRUNNER_TOKEN",
    ):
        assert needle in proc.stdout, needle
    # The failure-cause grep hint and the generous POST timeout advice.
    assert "curl -m 40" in proc.stdout
    # The quoting-safe pattern for callers that need raw curl shapes.
    assert "bash -c" in proc.stdout
    # Body contract: exactly two top-level options.
    assert '"playbook"' in proc.stdout
    assert '"run"' in proc.stdout


def test_no_args_prints_usage_to_stderr_and_exits_two(tmp_path):
    env_file = tmp_path / "env"
    env_file.write_text(f"PLAYRUNNER_API={FAKE_API}\nPLAYRUNNER_TOKEN={FAKE_TOKEN}\n")
    script = _render_script(tmp_path, env_file=str(env_file))
    proc = _run(script)
    assert proc.returncode == 2
    assert "usage: playrunner" in proc.stderr
    assert proc.stdout == ""


def test_missing_env_file_still_errors_with_rc_two(tmp_path):
    script = _render_script(tmp_path, env_file=str(tmp_path / "absent.env"))
    proc = _run(script, "true")
    assert proc.returncode == 2
    assert "missing or unreadable" in proc.stderr
    assert proc.stdout == ""


def test_exec_fallback_survives_help_special_case(tmp_path):
    env_file = tmp_path / "env"
    env_file.write_text(f"PLAYRUNNER_API={FAKE_API}\nPLAYRUNNER_TOKEN={FAKE_TOKEN}\n")
    script = _render_script(tmp_path, env_file=str(env_file))

    noop = _run(script, "true")
    assert noop.returncode == 0, noop.stderr

    # The env file is sourced (set -a) before the exec, visible to the child.
    seen = _run(script, "sh", "-c", 'printf "%s" "$PLAYRUNNER_TOKEN"')
    assert seen.returncode == 0
    assert seen.stdout == FAKE_TOKEN


def test_sourcing_overrides_stale_outer_exports(tmp_path):
    # The sourced env file wins even when the caller exports stale values,
    # because sourcing happens after the caller's process starts.
    env_file = tmp_path / "env"
    env_file.write_text(f"PLAYRUNNER_API={FAKE_API}\nPLAYRUNNER_TOKEN={FAKE_TOKEN}\n")
    script = _render_script(tmp_path, env_file=str(env_file))
    env = _env_without_playrunner_vars()
    env["PLAYRUNNER_TOKEN"] = "stale-value-from-outer-shell"
    seen = _run(script, "sh", "-c", 'printf "%s" "$PLAYRUNNER_TOKEN"', env=env)
    assert seen.stdout == FAKE_TOKEN
