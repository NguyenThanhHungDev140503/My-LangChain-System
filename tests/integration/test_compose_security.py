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

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_PATH = REPO_ROOT / "compose.yml"
DOCKERFILE_PATH = REPO_ROOT / "Dockerfile"
ENV_EXAMPLE_PATH = REPO_ROOT / ".env.example"
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"
LOCK_PATH = REPO_ROOT / "requirements.lock"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _read(path: Path) -> str:
    assert path.exists(), f"expected file missing: {path}"
    return path.read_text(encoding="utf-8")


def _section(text: str, header: str) -> str:
    """Return the text under a YAML ``header:`` line up to the next header.

    Lightweight enough for the small compose file we own; we do not pull
    PyYAML to keep test dependencies minimal.
    """

    lines = text.splitlines()
    start = None
    for idx, line in enumerate(lines):
        if line.strip() == header:
            start = idx + 1
            break
    if start is None:
        return ""
    end = len(lines)
    for idx in range(start, len(lines)):
        stripped = lines[idx].lstrip()
        if stripped and not stripped.startswith(("-", ">", "|")) and ":" in stripped.split("#", 1)[0]:
            # next top-level-ish header
            leading = len(lines[idx]) - len(lines[idx].lstrip())
            if leading <= 2:
                end = idx
                break
    return "\n".join(lines[start:end])


def _expected_settings_fields() -> set[str]:
    """Reflect Settings fields from the source rather than re-listing them."""

    src = (REPO_ROOT / "src" / "orchestrator" / "config.py").read_text(
        encoding="utf-8"
    )
    field_pattern = re.compile(r"^\s{4}([a-z_][a-z0-9_]*):\s", re.MULTILINE)
    fields = set(field_pattern.findall(src))
    # Drop helper properties that are not settings
    fields.discard("is_local")
    return fields


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def compose_text() -> str:
    return _read(COMPOSE_PATH)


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


# ---------------------------------------------------------------------------
# Network & service surface
# ---------------------------------------------------------------------------


def test_only_one_service(compose_text: str) -> None:
    """The compose file must declare exactly one service (``orchestrator``)."""

    services_block = _section(compose_text, "services:")
    # Sub-headers inside ``services:`` are top-level keys (no leading space).
    sub_headers = [
        line.strip().rstrip(":")
        for line in services_block.splitlines()
        if line and not line.startswith(" ") and line.lstrip()[0].isalpha()
    ]
    assert sub_headers == ["orchestrator"], (
        f"only the orchestrator service is allowed; found {sub_headers!r}"
    )


def test_external_network_is_only_dependency(compose_text: str) -> None:
    """The compose file must declare ``orchestrator_dependencies`` as external."""

    assert "orchestrator_dependencies:" in compose_text
    networks_block = _section(compose_text, "networks:")
    assert "external: true" in networks_block
    assert "name: orchestrator_dependencies" in networks_block
    # No second network definition
    network_lines = [
        line.strip()
        for line in networks_block.splitlines()
        if line.strip().endswith(":") and not line.strip().startswith("external")
    ]
    assert network_lines == ["orchestrator_dependencies:"], network_lines


def test_no_dependency_services_or_depends_on(compose_text: str) -> None:
    """``depends_on`` and second ``services`` would re-introduce the dependency
    surface this plan removes. Both must be absent."""

    assert "depends_on" not in compose_text, (
        "depends_on is forbidden; dependencies live on the external network"
    )


def test_no_fallback_default_endpoint(compose_text: str, env_example_text: str) -> None:
    """The 9router endpoint must always point at the in-network hostname."""

    assert "NINE_ROUTER_BASE_URL:-http://9router:8000/v1" in compose_text
    assert "NINE_ROUTER_BASE_URL=http://9router:8000/v1" in env_example_text
    # No localhost / 127.0.0.1 placeholder pointing model calls at the host.
    assert "NINE_ROUTER_BASE_URL:-http://localhost" not in compose_text
    assert "NINE_ROUTER_BASE_URL:-http://127.0.0.1" not in compose_text


# ---------------------------------------------------------------------------
# Ports, UID, capabilities
# ---------------------------------------------------------------------------


def test_loopback_published_port(compose_text: str) -> None:
    """Exactly one port mapping; loopback-only on 8000."""

    port_lines = [
        line.strip()
        for line in compose_text.splitlines()
        if line.strip().startswith("- ") and "127.0.0.1:" in line
    ]
    assert port_lines == [
        '- "127.0.0.1:${APP_PORT:-8000}:8000"'
    ], f"loopback-only port expected; got {port_lines!r}"

    # Hard ban on 0.0.0.0 / LAN-side publishes
    for forbidden in ("0.0.0.0:8000", "0.0.0.0:${", "${APP_PORT:-8000}:8000"):
        assert forbidden not in compose_text, (
            f"forbidden non-loopback publish string: {forbidden}"
        )


def test_finite_resources(compose_text: str) -> None:
    """CPU and memory must be finite expressions, not ``unlimited``."""

    cpus_line = next(
        (line for line in compose_text.splitlines() if line.strip().startswith("cpus:")), None
    )
    assert cpus_line is not None, "cpus must be set"
    cpus_value = cpus_line.split(":", 1)[1].strip()
    assert cpus_value, "cpus value must not be empty"
    # Allow ${ORCHESTRATOR_CPUS:-1.0} style with a numeric fallback
    assert re.fullmatch(r'\$\{ORCHESTRATOR_CPUS:-[0-9]+(\.[0-9]+)?\}', cpus_value), (
        f"cpus must use ORCHESTRATOR_CPUS with numeric fallback; got {cpus_value!r}"
    )

    mem_line = next(
        (line for line in compose_text.splitlines() if line.strip().startswith("mem_limit:")), None
    )
    assert mem_line is not None, "mem_limit must be set"
    mem_value = mem_line.split(":", 1)[1].strip()
    assert mem_value, "mem_limit must not be empty"
    assert re.fullmatch(r'\$\{ORCHESTRATOR_MEM_LIMIT:-[0-9]+[kmg]\}', mem_value), (
        f"mem_limit must use ORCHESTRATOR_MEM_LIMIT with numeric fallback; got {mem_value!r}"
    )


def test_non_root_uid(compose_text: str) -> None:
    """Runtime UID must be exactly 10001:10001."""

    user_line = next(
        (line for line in compose_text.splitlines() if line.strip().startswith("user:")), None
    )
    assert user_line is not None, "user directive is required"
    assert user_line.split(":", 1)[1].strip().strip('"') == "10001:10001", (
        f"non-root UID must be 10001:10001; got {user_line!r}"
    )


def test_capabilities_dropped_and_no_new_privileges(compose_text: str) -> None:
    """All capabilities dropped, no-new-privileges enabled."""

    assert "cap_drop:" in compose_text
    cap_block = _section(compose_text, "cap_drop:")
    assert "- ALL" in cap_block
    assert "no-new-privileges:true" in compose_text


def test_read_only_filesystem_with_tmpfs(compose_text: str) -> None:
    """Root filesystem is read-only; /tmp is the only writable scratch."""

    assert "read_only: true" in compose_text
    assert "tmpfs:" in compose_text
    assert "/tmp:" in compose_text


# ---------------------------------------------------------------------------
# Environment mapping
# ---------------------------------------------------------------------------


def test_environment_covers_all_settings_fields(compose_text: str) -> None:
    """Every ``Settings`` field must appear in the compose environment block."""

    env_block = _section(compose_text, "environment:")
    declared = set(re.findall(r"^([A-Z][A-Z0-9_]+):", env_block, re.MULTILINE))
    expected_settings = {
        name.upper() for name in _expected_settings_fields()
    }
    missing = expected_settings - declared
    assert not missing, f"Settings fields missing from compose environment: {missing}"
    # Resource vars must also be exposed
    assert {"ORCHESTRATOR_CPUS", "ORCHESTRATOR_MEM_LIMIT"}.issubset(declared), (
        "ORCHESTRATOR_CPUS and ORCHESTRATOR_MEM_LIMIT must be declared in environment"
    )


def test_no_env_file_inheritance(compose_text: str) -> None:
    """Operators must not accidentally leak host env via ``env_file``."""

    assert "env_file:" not in compose_text, (
        "env_file would silently inherit host environment; map explicitly"
    )


def test_probe_and_tracing_off_by_default(compose_text: str) -> None:
    """``ENABLE_MODEL_PROBE`` and ``LANGSMITH_TRACING`` must default to ``false``."""

    env_block = _section(compose_text, "environment:")
    assert re.search(
        r"^ENABLE_MODEL_PROBE:\s+\$\{ENABLE_MODEL_PROBE:-false\}",
        env_block,
        re.MULTILINE,
    ), "ENABLE_MODEL_PROBE default must be false"
    assert re.search(
        r"^LANGSMITH_TRACING:\s+\$\{LANGSMITH_TRACING:-false\}",
        env_block,
        re.MULTILINE,
    ), "LANGSMITH_TRACING default must be false"


# ---------------------------------------------------------------------------
# Healthcheck
# ---------------------------------------------------------------------------


def test_healthcheck_targets_liveness(compose_text: str) -> None:
    """Healthcheck must hit ``/health/live`` with a bounded schedule."""

    assert "healthcheck:" in compose_text
    block = _section(compose_text, "healthcheck:")
    assert "/health/live" in block
    # Finite schedule
    for directive in ("interval:", "timeout:", "retries:", "start_period:"):
        assert directive in block, f"missing healthcheck directive: {directive}"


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

    assert re.search(r"^\s*useradd.*--uid\s+10001", dockerfile_text, re.MULTILINE), (
        "Dockerfile must create a user with UID 10001"
    )
    assert re.search(r"^\s*USER\s+orchestrator:10001", dockerfile_text, re.MULTILINE), (
        "Dockerfile must USER orchestrator:10001"
    )


def test_dockerfile_base_is_python_312_slim(dockerfile_text: str) -> None:
    """Pinned base image, slim variant, exact tag."""

    first_from = dockerfile_text.splitlines()[0]
    assert first_from.startswith("FROM python:3.12.11-slim-bookworm"), first_from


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
    """Every direct dep pinned in ``pyproject.toml`` (with ``==``) must
    appear in ``requirements.lock`` with the same version."""

    pinned = re.findall(r'"([A-Za-z0-9_.\-]+)==([0-9][^"]*)"', pyproject_text)
    assert pinned, "pyproject.toml must pin direct deps with =="
    for name, ver in pinned:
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
