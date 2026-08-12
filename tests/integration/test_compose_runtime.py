"""Runtime integration tests for the orchestrator container.

These tests are **opt-in**:

* ``ORCHESTRATOR_RUNTIME_TESTS != "1"`` → every test is skipped.
* Docker daemon unreachable → every test is skipped.
* The ``orchestrator_dependencies`` external network missing → every
  test is skipped.

When the gating conditions are met, the tests:

1. ``docker compose build`` the orchestrator image.
2. ``docker compose up -d`` it (using a unique project name).
3. Hit ``/health/live`` and assert 200.
4. Read the container's ``/proc/1/cmdline`` to confirm one uvicorn worker.
5. Read ``/proc/self/status`` to confirm UID 10001.
6. Assert no credential markers in the response body or ``docker compose logs``.
7. Tear the stack down. **The external network is never created or deleted.**

The split from ``test_compose_security.py`` keeps CI without Docker
ship-able while letting operators verify the actual runtime contract.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
import uuid
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = REPO_ROOT / "compose.yml"
EXTERNAL_NETWORK = "orchestrator_dependencies"

SECRET_PATTERNS = (
    "NINE_ROUTER_API_KEY",
    "LANGSMITH_API_KEY",
    "9router_api_key",
    "langsmith_api_key",
)


# ---------------------------------------------------------------------------
# Gate helpers
# ---------------------------------------------------------------------------


def _runtime_enabled() -> bool:
    return os.environ.get("ORCHESTRATOR_RUNTIME_TESTS") == "1"


def _docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        result = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (subprocess.SubprocessError, OSError):
        return False
    return result.returncode == 0


def _external_network_present() -> bool:
    try:
        result = subprocess.run(
            [
                "docker",
                "network",
                "inspect",
                EXTERNAL_NETWORK,
                "--format",
                "{{.Id}}",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (subprocess.SubprocessError, OSError):
        return False
    return result.returncode == 0


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


# ---------------------------------------------------------------------------
# Skip-on-missing fixtures
# ---------------------------------------------------------------------------


pytestmark = pytest.mark.skipif(
    not _runtime_enabled(),
    reason="set ORCHESTRATOR_RUNTIME_TESTS=1 to enable compose runtime tests",
)


@pytest.fixture(scope="module")
def docker_daemon() -> None:
    if not _docker_available():
        pytest.skip("docker daemon not reachable")
    if not _external_network_present():
        pytest.skip(
            f"external network {EXTERNAL_NETWORK!r} not present; cannot join"
        )


# ---------------------------------------------------------------------------
# Project lifecycle
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def compose_project(docker_daemon: None) -> dict:
    """Bring up a unique project, return helpers, tear it down on exit."""

    if not COMPOSE_FILE.exists():
        pytest.skip(f"compose file missing: {COMPOSE_FILE}")

    project_name = f"orch-runtest-{uuid.uuid4().hex[:8]}"
    host_port = 18000 + (uuid.uuid4().int % 1000)
    while not _port_free(host_port):
        host_port = 18000 + (uuid.uuid4().int % 1000)

    env = os.environ.copy()
    env["APP_PORT"] = str(host_port)
    env["NINE_ROUTER_API_KEY"] = "replace-with-secret"
    env["LANGSMITH_API_KEY"] = "replace-with-secret"
    env["COMPOSE_PROJECT_NAME"] = project_name

    def _run(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                project_name,
                "-f",
                str(COMPOSE_FILE),
                *args,
            ],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            check=check,
        )

    try:
        _run("build", "orchestrator")
        _run("up", "-d", "orchestrator")

        # Wait for healthcheck or live endpoint up to 60s.
        deadline = time.time() + 60
        last_status: int | None = None
        while time.time() < deadline:
            try:
                resp = subprocess.run(
                    [
                        "curl",
                        "-fsS",
                        f"http://127.0.0.1:{host_port}/health/live",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if resp.returncode == 0:
                    last_status = 200
                    break
            except (subprocess.SubprocessError, OSError):
                pass
            time.sleep(1)
        assert last_status == 200, "orchestrator did not become healthy in time"

        yield {
            "project_name": project_name,
            "host_port": host_port,
            "run": _run,
            "env": env,
        }
    finally:
        # Always tear down — never delete the external network.
        try:
            _run("down", "--remove-orphans", check=False)
        except subprocess.SubprocessError:
            pass


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_healthcheck_endpoint_returns_ok(compose_project: dict) -> None:
    """/health/live must return 200 with the canonical payload."""

    result = subprocess.run(
        ["curl", "-fsS", f"http://127.0.0.1:{compose_project['host_port']}/health/live"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "ok"
    assert payload["service"] == "langchain-research-orchestrator"


def test_no_secret_in_health_response(compose_project: dict) -> None:
    """The liveness body must not echo any secret marker."""

    result = subprocess.run(
        ["curl", "-fsS", f"http://127.0.0.1:{compose_project['host_port']}/health/live"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    body = result.stdout
    for marker in SECRET_PATTERNS:
        assert marker not in body, f"secret marker {marker!r} leaked into /health/live"
    # Belt-and-braces: no Bearer or sk- prefix.
    assert "Bearer " not in body
    assert "sk-" not in body


def test_container_runs_single_worker(compose_project: dict) -> None:
    """``/proc/1/cmdline`` must include ``--workers 1``."""

    cmd_result = subprocess.run(
        [
            "docker",
            "exec",
            "orchestrator",
            "cat",
            "/proc/1/cmdline",
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert cmd_result.returncode == 0, cmd_result.stderr
    cmdline = cmd_result.stdout.replace("\x00", " ")
    assert "--workers" in cmdline
    assert " 1" in cmdline, f"workers value must be 1; got: {cmdline!r}"


def test_container_runs_as_uid_10001(compose_project: dict) -> None:
    """The orchestrator process must run as UID 10001."""

    id_result = subprocess.run(
        [
            "docker",
            "exec",
            "orchestrator",
            "id",
            "-u",
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert id_result.returncode == 0, id_result.stderr
    assert id_result.stdout.strip() == "10001", id_result.stdout


def test_no_secret_in_container_logs(compose_project: dict) -> None:
    """``docker compose logs`` must not echo any secret marker."""

    result = compose_project["run"]("logs", "--no-color", "orchestrator")
    assert result.returncode == 0, result.stderr
    log_blob = result.stdout
    for marker in SECRET_PATTERNS:
        assert marker not in log_blob, (
            f"secret marker {marker!r} leaked into container logs"
        )
    assert "Bearer " not in log_blob
    assert "sk-" not in log_blob


def test_external_network_was_not_modified(compose_project: dict) -> None:
    """The test must never create or delete the external network."""

    assert _external_network_present(), (
        "external network was deleted during the runtime test — this is forbidden"
    )


def test_only_loopback_published_port(compose_project: dict) -> None:
    """``docker compose ps`` must show a loopback-only port mapping."""

    result = compose_project["run"]("ps", "--format", "json", "orchestrator")
    assert result.returncode == 0, result.stderr
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    assert rows, "compose ps returned no rows"
    publishers = rows[0].get("Publishers") or []
    assert publishers, "no published ports visible to docker"
    for entry in publishers:
        bind_ip = entry.get("URL") or ""
        if bind_ip:
            assert bind_ip == "127.0.0.1", (
                f"published port binds {bind_ip!r}; loopback required"
            )
        assert entry.get("PublishedPort") == compose_project["host_port"]
