"""Static, Docker-free assertions about the deployment envelope.

These tests parse ``compose.yml``, ``Dockerfile``, ``.env.example``,
``pyproject.toml``, and ``requirements.lock`` as plain text. They exist
so CI without a Docker daemon can still prove the deployment surface
matches Phase 1's contract. Runtime checks live in
``test_compose_runtime.py``.

Contract enforced here:

* The compose file declares ``orchestrator_dependencies`` as the *only*
  network, marks it ``external: true``, and never defines a second
  service, a second port, or a ``depends_on`` block.
* The published port is exactly ``127.0.0.1:<APP_PORT or 8000>:8000``.
* Resource limits (``cpus``, ``mem_limit``) are finite.
* The runtime UID is exactly ``10001:10001``.
* The healthcheck hits ``/health/live`` and uses a finite schedule.
* Environment mapping includes every field on ``Settings`` plus the two
  resource vars, with a non-fallback 9router endpoint.
* The Dockerfile copies ``requirements.lock`` before any source, installs
  with ``--require-hashes``, and runs as UID 10001.
* ``requirements.lock`` carries SHA-256 hash entries and the same package
  pins as ``pyproject.toml``.
* No live credentials appear in the checked-in artifacts.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_PATH = REPO_ROOT / "compose.yml"
DOCKERFILE_PATH = REPO_ROOT / "Dockerfile"
ENV_EXAMPLE_PATH = REPO_ROOT / ".env.example"
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
LOCK_PATH = REPO_ROOT / "requirements.lock"
SETTINGS_PATH = REPO_ROOT / "src" / "orchestrator" / "config.py"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _read(path: Path) -> str:
    assert path.exists(), f"expected file missing: {path}"
    return path.read_text(encoding="utf-8")


def _load_compose(path: Path) -> dict:
    return yaml.safe_load(_read(path))


def _expected_settings_fields() -> set[str]:
    """Reflect Settings fields from the source rather than re-listing them."""

    src = _read(SETTINGS_PATH)
    field_pattern = re.compile(r"^\s{4}([a-z_][a-z0-9_]*):\s", re.MULTILINE)
    fields = set(field_pattern.findall(src))
    fields.discard("is_local")
    return fields


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def compose_text() -> str:
    return _read(COMPOSE_PATH)


@pytest.fixture(scope="module")
def compose_doc() -> dict:
    return _load_compose(COMPOSE_PATH)


@pytest.fixture(scope="module")
def dockerfile_text() -> str:
    return _read(DOCKERFILE_PATH)


@pytest.fixture(scope="module")
def env_example_text() -> str:
    return _read(ENV_EXAMPLE_PATH)


@pytest.fixture(scope="module")
def lock_text() -> str:
    return _read(LOCK_PATH)


@pytest.fixture(scope="module")
def pyproject_text() -> str:
    return _read(PYPROJECT_PATH)


@pytest.fixture(scope="module")
def orchestrator(compose_doc: dict) -> dict:
    services = compose_doc.get("services", {})
    assert set(services) == {"orchestrator"}, (
        f"only the orchestrator service is allowed; found {sorted(services)!r}"
    )
    return services["orchestrator"]


# ---------------------------------------------------------------------------
# Network & service surface
# ---------------------------------------------------------------------------


def test_only_one_service(orchestrator: dict) -> None:
    """Sanity-check: the single service block is what other tests rely on."""

    assert isinstance(orchestrator, dict)
    assert orchestrator.get("container_name") == "orchestrator"


def test_external_network_is_only_dependency(compose_doc: dict) -> None:
    """``orchestrator_dependencies`` is the only network and is external."""

    networks = compose_doc.get("networks", {})
    assert set(networks) == {"orchestrator_dependencies"}, networks
    entry = networks["orchestrator_dependencies"]
    assert entry.get("external") is True
    assert entry.get("name") == "orchestrator_dependencies"


def test_orchestrator_joins_only_external_network(orchestrator: dict) -> None:
    """The service must join exactly the external network."""

    assert orchestrator.get("networks") == ["orchestrator_dependencies"], (
        f"orchestrator must join only orchestrator_dependencies; got {orchestrator.get('networks')!r}"
    )


def test_no_dependency_services_or_depends_on(orchestrator: dict) -> None:
    """``depends_on`` would re-introduce the dependency surface this plan removes."""

    assert "depends_on" not in orchestrator, (
        "depends_on is forbidden; dependencies live on the external network"
    )


def test_no_fallback_default_endpoint(compose_text: str, env_example_text: str) -> None:
    """The 9router endpoint must always point at the in-network hostname."""

    assert "NINE_ROUTER_BASE_URL:-http://9router:8000/v1" in compose_text
    assert "NINE_ROUTER_BASE_URL=http://9router:8000/v1" in env_example_text
    assert "NINE_ROUTER_BASE_URL:-http://localhost" not in compose_text
    assert "NINE_ROUTER_BASE_URL:-http://127.0.0.1" not in compose_text


# ---------------------------------------------------------------------------
# Ports, UID, capabilities
# ---------------------------------------------------------------------------


def test_loopback_published_port(orchestrator: dict) -> None:
    """Exactly one port mapping; loopback-only on 8000."""

    ports = orchestrator.get("ports", [])
    assert ports == ["127.0.0.1:${APP_PORT:-8000}:8000"], (
        f"loopback-only port expected; got {ports!r}"
    )


def test_finite_resources(orchestrator: dict) -> None:
    """CPU and memory must be finite expressions, not ``unlimited``."""

    cpus = orchestrator.get("cpus")
    assert cpus is not None, "cpus must be set"
    assert re.fullmatch(r'\$\{ORCHESTRATOR_CPUS:-[0-9]+(\.[0-9]+)?\}', cpus), (
        f"cpus must use ORCHESTRATOR_CPUS with numeric fallback; got {cpus!r}"
    )

    mem_limit = orchestrator.get("mem_limit")
    assert mem_limit is not None, "mem_limit must be set"
    assert re.fullmatch(r'\$\{ORCHESTRATOR_MEM_LIMIT:-[0-9]+[kmg]\}', mem_limit), (
        f"mem_limit must use ORCHESTRATOR_MEM_LIMIT with numeric fallback; got {mem_limit!r}"
    )


def test_non_root_uid(orchestrator: dict) -> None:
    """Runtime UID must be exactly 10001:10001."""

    assert orchestrator.get("user") == "10001:10001", (
        f"non-root UID must be 10001:10001; got {orchestrator.get('user')!r}"
    )


def test_capabilities_dropped_and_no_new_privileges(orchestrator: dict) -> None:
    """All capabilities dropped, no-new-privileges enabled."""

    assert orchestrator.get("cap_drop") == ["ALL"]
    assert orchestrator.get("security_opt") == ["no-new-privileges:true"]


def test_read_only_filesystem_with_tmpfs(orchestrator: dict) -> None:
    """Root filesystem is read-only; /tmp is the only writable scratch."""

    assert orchestrator.get("read_only") is True
    tmpfs = orchestrator.get("tmpfs", [])
    assert any(entry.startswith("/tmp") for entry in tmpfs), (
        f"/tmp must appear in tmpfs entries; got {tmpfs!r}"
    )


# ---------------------------------------------------------------------------
# Environment mapping
# ---------------------------------------------------------------------------


def test_environment_covers_all_settings_fields(orchestrator: dict) -> None:
    """Every ``Settings`` field must appear in the compose environment block."""

    env = orchestrator.get("environment", {})
    declared = set(env)
    expected_settings = {name.upper() for name in _expected_settings_fields()}
    missing = expected_settings - declared
    assert not missing, f"Settings fields missing from compose environment: {missing}"
    assert {"ORCHESTRATOR_CPUS", "ORCHESTRATOR_MEM_LIMIT"}.issubset(declared), (
        "ORCHESTRATOR_CPUS and ORCHESTRATOR_MEM_LIMIT must be declared in environment"
    )


def test_no_env_file_inheritance(orchestrator: dict) -> None:
    """Operators must not accidentally leak host env via ``env_file``."""

    assert "env_file" not in orchestrator, (
        "env_file would silently inherit host environment; map explicitly"
    )


def test_probe_and_tracing_off_by_default(orchestrator: dict) -> None:
    """``ENABLE_MODEL_PROBE`` and ``LANGSMITH_TRACING`` must default to ``false``."""

    env = orchestrator.get("environment", {})
    assert env.get("ENABLE_MODEL_PROBE") == "${ENABLE_MODEL_PROBE:-false}", (
        f"ENABLE_MODEL_PROBE default must be false; got {env.get('ENABLE_MODEL_PROBE')!r}"
    )
    assert env.get("LANGSMITH_TRACING") == "${LANGSMITH_TRACING:-false}", (
        f"LANGSMITH_TRACING default must be false; got {env.get('LANGSMITH_TRACING')!r}"
    )


def test_single_worker_command(orchestrator: dict) -> None:
    """The container must run exactly one uvicorn worker."""

    cmd = orchestrator.get("command", [])
    assert cmd == [
        "uvicorn",
        "orchestrator.main:app",
        "--host",
        "0.0.0.0",
        "--port",
        "8000",
        "--workers",
        "1",
    ], cmd


# ---------------------------------------------------------------------------
# Healthcheck
# ---------------------------------------------------------------------------


def test_healthcheck_targets_liveness(orchestrator: dict) -> None:
    """Healthcheck must hit ``/health/live`` with a bounded schedule."""

    healthcheck = orchestrator.get("healthcheck")
    assert healthcheck, "healthcheck must be defined"
    test = healthcheck.get("test")
    assert isinstance(test, list)
    payload = " ".join(str(part) for part in test)
    assert "/health/live" in payload
    for directive in ("interval", "timeout", "retries", "start_period"):
        assert directive in healthcheck, f"missing healthcheck directive: {directive}"


# ---------------------------------------------------------------------------
# Dockerfile
# ---------------------------------------------------------------------------


def test_dockerfile_lockfile_before_source(dockerfile_text: str) -> None:
    """``requirements.lock`` must be COPYed before any source directory and
    installed with ``--require-hashes``."""

    lock_copy = dockerfile_text.find("COPY requirements.lock")
    src_copy = dockerfile_text.find("COPY src ./src")
    pip_require_hashes = dockerfile_text.find("--require-hashes")

    assert lock_copy != -1, "Dockerfile must COPY requirements.lock"
    assert src_copy != -1, "Dockerfile must COPY src/"
    assert lock_copy < src_copy, "requirements.lock must be copied before src/"
    assert pip_require_hashes != -1 and pip_require_hashes < src_copy, (
        "pip install --require-hashes must run before src/ is copied"
    )


def test_dockerfile_runs_as_non_root(dockerfile_text: str) -> None:
    """The image must set USER to a non-root account; the runtime UID is 10001."""

    assert re.search(r"\buseradd\b[^\n]*--uid\s+10001", dockerfile_text), (
        "Dockerfile must create a user with UID 10001"
    )
    assert re.search(r"^\s*USER\s+orchestrator:10001\s*$", dockerfile_text, re.MULTILINE), (
        "Dockerfile must USER orchestrator:10001"
    )


def test_dockerfile_base_is_python_312_slim(dockerfile_text: str) -> None:
    """Pinned base image, slim variant, exact tag."""

    from_match = re.search(r"^FROM\s+(\S+)", dockerfile_text, re.MULTILINE)
    assert from_match is not None, "Dockerfile must declare a FROM"
    assert from_match.group(1) == "python:3.12.11-slim-bookworm", from_match.group(1)


def test_dockerfile_source_install_is_no_deps(dockerfile_text: str) -> None:
    """``pip install --no-deps .`` keeps source install cheap and deterministic."""

    assert re.search(r"pip install --no-deps \.", dockerfile_text), (
        "Dockerfile must install source with pip install --no-deps ."
    )


# ---------------------------------------------------------------------------
# Lockfile
# ---------------------------------------------------------------------------


def test_lockfile_carries_hash_entries(lock_text: str) -> None:
    """At least one pinned package with a non-trivial SHA-256 hash."""

    hashes = re.findall(r"--hash=sha256:([0-9a-f]{64})", lock_text)
    assert len(hashes) >= 10, (
        f"expected at least 10 SHA-256 hashes; found {len(hashes)}"
    )


def test_lockfile_pins_match_pyproject(pyproject_text: str, lock_text: str) -> None:
    """Every direct *runtime* dep pinned in ``pyproject.toml`` (with ``==``)
    must appear in ``requirements.lock`` with the same version. ``dev`` extras
    are intentionally not part of the runtime lockfile."""

    pinned = re.findall(r'"([A-Za-z0-9_.\-]+)==([0-9][^"]*)"', pyproject_text)
    assert pinned, "pyproject.toml must pin direct deps with =="
    dev_extras_match = re.search(
        r"\[project\.optional-dependencies\]\s*dev\s*=\s*\[(?P<body>[^\]]+)\]",
        pyproject_text,
        re.DOTALL,
    )
    dev_packages: set[str] = set()
    if dev_extras_match:
        dev_packages = set(re.findall(r'"([A-Za-z0-9_.\-]+)', dev_extras_match.group("body")))
    for name, ver in pinned:
        if name in dev_packages:
            continue
        spec = f"{name}=={ver}"
        assert spec in lock_text, f"{spec} missing from requirements.lock"


# ---------------------------------------------------------------------------
# No live credentials
# ---------------------------------------------------------------------------


def test_checked_in_artifacts_have_no_live_credentials(
    compose_text: str,
    dockerfile_text: str,
    env_example_text: str,
) -> None:
    """Belt-and-braces: no ``sk-…``, ``Bearer …``, or real-looking keys."""

    secret_patterns = [
        re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
        re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{8,}"),
        re.compile(r"9router[_-]?api[_-]?key\s*[:=]\s*sk-", re.IGNORECASE),
        re.compile(r"langsmith[_-]?api[_-]?key\s*[:=]\s*sk-", re.IGNORECASE),
    ]
    for name, blob in (
        ("compose.yml", compose_text),
        ("Dockerfile", dockerfile_text),
        (".env.example", env_example_text),
    ):
        for pat in secret_patterns:
            assert not pat.search(blob), (
                f"live credential pattern {pat.pattern!r} found in {name}"
            )


def test_env_example_uses_placeholder_secrets(env_example_text: str) -> None:
    """``.env.example`` must carry only placeholder strings for required secrets."""

    assert re.search(
        r"^NINE_ROUTER_API_KEY=replace-with-secret$",
        env_example_text,
        re.MULTILINE,
    )
    assert re.search(
        r"^LANGSMITH_API_KEY=replace-with-secret$",
        env_example_text,
        re.MULTILINE,
    )
