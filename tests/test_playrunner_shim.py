"""Tests for the playrunner client shim template (composition-hermes-jarvis).

The template's only Jinja interpolation is the ``{{ ansible_managed }}``
comment; everything else is literal shell, so the tests render by
neutralizing that line and executing the result. CI has no bash-visible
controller, so the exec fallback is exercised against a throwaway env file
with dummy credentials and a no-op command.

Dummy credentials in this file are placeholders by design - they must never
be replaced with real controller secrets.

The ``api`` builtin (composition-hermes-jarvis) composes the URL and the
Authorization header inside the shim from the freshly sourced env file;
tests exercise it against a localhost HTTP echo server with none of the
PLAYRUNNER_* variables exported (the exact 401-trap scenario it exists for).
"""
import http.server
import json
import os
import pathlib
import subprocess
import threading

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


# ---------------------------------------------------------------------------
# api builtin: URL + Authorization header are composed inside the shim, so
# the caller never expands $PLAYRUNNER_TOKEN (the 401 trap).


class _EchoServer:
    """One-shot localhost HTTP server capturing requests; replies 200/JSON."""

    def __init__(self):
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer._serve(self)

            def do_POST(self):
                outer._serve(self)

            def log_message(self, fmt, *args):
                pass

        self.requests = []
        self._httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def _serve(self, handler):
        length = int(handler.headers.get("Content-Length") or 0)
        self.requests.append(
            {
                "method": handler.command,
                "path": handler.path,
                "authorization": handler.headers.get("Authorization"),
                "content_type": handler.headers.get("Content-Type"),
                "body": handler.rfile.read(length).decode() if length else None,
            }
        )
        payload = json.dumps({"ok": True, "service": "playrunner"}).encode()
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)

    def close(self):
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=5)


def _api_script(tmp_path, env_lines):
    env_file = tmp_path / "env"
    env_file.write_text("\n".join(env_lines) + ("\n" if env_lines else ""))
    return _render_script(tmp_path, env_file=str(env_file))


def test_api_get_composes_auth_from_the_env_file(tmp_path):
    server = _EchoServer()
    try:
        script = _api_script(
            tmp_path,
            [
                f"PLAYRUNNER_API=http://127.0.0.1:{server.port}",
                f"PLAYRUNNER_TOKEN={FAKE_TOKEN}",
            ],
        )
        # None of the vars are exported - this is the outer-shell 401 trap.
        proc = _run(script, "api", "GET", "/api/v1/info")
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout) == {"ok": True, "service": "playrunner"}
        assert proc.stderr == "", proc.stderr
        assert server.requests == [
            {
                "method": "GET",
                "path": "/api/v1/info",
                "authorization": f"Bearer {FAKE_TOKEN}",
                "content_type": None,
                "body": None,
            }
        ]
    finally:
        server.close()


def test_api_post_forwards_extra_curl_args(tmp_path):
    server = _EchoServer()
    try:
        script = _api_script(
            tmp_path,
            [
                f"PLAYRUNNER_API=http://127.0.0.1:{server.port}",
                f"PLAYRUNNER_TOKEN={FAKE_TOKEN}",
            ],
        )
        body = '{"playbook": {"limit": ["minipc-8gb-camina"], "check": true}}'
        proc = _run(
            script,
            "api",
            "POST",
            "/api/v1/playbooks/utility/playrunner-smoke/run",
            "-m",
            "5",
            "-H",
            "Content-Type: application/json",
            "-d",
            body,
        )
        assert proc.returncode == 0, proc.stderr
        [req] = server.requests
        assert req["method"] == "POST"
        assert req["path"] == "/api/v1/playbooks/utility/playrunner-smoke/run"
        assert req["authorization"] == f"Bearer {FAKE_TOKEN}"
        assert req["body"] == body
        # The caller's explicit content header was forwarded: curl receives
        # ours plus this one, and the explicit one wins in practice.
        assert req["content_type"] == "application/json"
    finally:
        server.close()


def test_api_rereads_the_env_file_per_call(tmp_path):
    # Rotation simulation: each invocation sources its own env file, so a
    # rewritten token is picked up by the very next call.
    server = _EchoServer()
    try:
        script = _api_script(
            tmp_path,
            [
                f"PLAYRUNNER_API=http://127.0.0.1:{server.port}",
                "PLAYRUNNER_TOKEN=dummy-rotation-token-a",
            ],
        )
        first = _run(script, "api", "GET", "/api/v1/info")
        assert first.returncode == 0, first.stderr

        env_file = tmp_path / "env"
        env_file.write_text(
            f"PLAYRUNNER_API=http://127.0.0.1:{server.port}\n"
            "PLAYRUNNER_TOKEN=dummy-rotation-token-b\n"
        )
        second = _run(script, "api", "GET", "/api/v1/info")
        assert second.returncode == 0, second.stderr
        assert [r["authorization"] for r in server.requests] == [
            "Bearer dummy-rotation-token-a",
            "Bearer dummy-rotation-token-b",
        ]
    finally:
        server.close()


def test_api_usage_and_path_errors_are_rc_two(tmp_path):
    script = _api_script(
        tmp_path,
        [
            f"PLAYRUNNER_API={FAKE_API}",  # unreachable; error cases exit 2
            f"PLAYRUNNER_TOKEN={FAKE_TOKEN}",
        ],
    )
    proc = _run(script, "api")
    assert proc.returncode == 2
    assert "usage: playrunner api" in proc.stderr

    proc = _run(script, "api", "GET")
    assert proc.returncode == 2
    assert "usage: playrunner api" in proc.stderr

    proc = _run(script, "api", "GET", "api/v1/info")  # missing leading slash
    assert proc.returncode == 2
    assert "PATH must start with /" in proc.stderr


def test_api_reports_missing_credentials_after_sourcing(tmp_path):
    script = _api_script(tmp_path, ["OTHER=1"])  # no credentials at all
    proc = _run(script, "api", "GET", "/api/v1/info")
    assert proc.returncode == 2
    assert "PLAYRUNNER_API missing after sourcing" in proc.stderr
    # The error names the env file path, never the file contents.
    assert "OTHER=1" not in proc.stderr


def test_help_documents_the_api_builtin(tmp_path):
    script = _render_script(tmp_path, env_file=str(tmp_path / "absent.env"))
    proc = _run(script, "--help")
    for needle in (
        "playrunner api METHOD /path [extra curl args...]",
        "-m 40",  # generous run-POST timeout advice
        "-sS -m 20",  # documented default
        "401",  # the trap the builtin exists for
        "PLAYRUNNER_API",
        "PLAYRUNNER_TOKEN",
    ):
        assert needle in proc.stdout, needle
