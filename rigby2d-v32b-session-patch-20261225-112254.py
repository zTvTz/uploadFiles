from __future__ import annotations

import ast
import hashlib
import os
import shutil
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
BACKUP_ROOT = ROOT / "backups"
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
BACKUP = BACKUP_ROOT / f"v32b-session-{STAMP}"

COORDINATOR = ROOT / "src/rigby2d_agent/model_tier_coordinator.py"
SESSION = ROOT / "src/rigby2d_agent/model_escalation_session.py"
TESTS = ROOT / "tests/test_model_escalation_session.py"

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)

SESSION_SOURCE = r'''
from __future__ import annotations

import asyncio
import inspect
import threading
import uuid
from typing import Callable

from rigby2d_agent.model_escalation import (
    ModelEscalationEvent,
    ModelEscalationRequest,
)
from rigby2d_agent.model_tier_coordinator import (
    ModelTier,
    ModelTierCoordinator,
    ModelUsagePolicy,
)


class ModelEscalationSession:
    """Task-scoped model session with explicit semantic escalation.

    The session snapshots the coordinator policy at creation time.
    It never accesses model endpoints directly. Model calls and cloud
    continuation are delegated to controlled coordinator methods.
    """

    def __init__(
        self,
        coordinator: ModelTierCoordinator,
        *,
        policy_snapshot: ModelUsagePolicy,
        event_callback: Callable[[ModelEscalationEvent], None] | None = None,
    ) -> None:
        if not isinstance(coordinator, ModelTierCoordinator):
            raise TypeError("coordinator must be a ModelTierCoordinator.")

        if not isinstance(policy_snapshot, ModelUsagePolicy):
            raise TypeError("policy_snapshot must be a ModelUsagePolicy.")

        if event_callback is not None and not callable(event_callback):
            raise TypeError("event_callback must be callable or None.")

        if event_callback is not None and (
            inspect.iscoroutinefunction(event_callback)
            or inspect.iscoroutinefunction(
                getattr(event_callback, "__call__", None)
            )
        ):
            raise TypeError("event_callback must be synchronous.")

        self._coordinator = coordinator
        self._policy_snapshot = policy_snapshot
        self._event_callback = event_callback
        self._state_lock = threading.RLock()
        self._request_lock = asyncio.Lock()
        self._last_successful_tier: ModelTier | None = None
        self._escalated = False

    @property
    def policy_snapshot(self) -> ModelUsagePolicy:
        return self._policy_snapshot

    @property
    def escalated(self) -> bool:
        with self._state_lock:
            return self._escalated

    def _emit(self, event: ModelEscalationEvent) -> None:
        callback = self._event_callback
        if callback is None:
            return

        try:
            result = callback(event)
            if inspect.isawaitable(result):
                close = getattr(result, "close", None)
                if callable(close):
                    close()
                raise TypeError(
                    "event_callback must be synchronous and return None."
                )
        except Exception:
            # Audit failures must never alter model execution.
            return

    async def complete(self, request):
        """Complete one request using this session's policy snapshot."""
        async with self._request_lock:
            with self._state_lock:
                self._last_successful_tier = None
                escalated = self._escalated

            def observe_tier(event) -> None:
                with self._state_lock:
                    if event.outcome == "success":
                        self._last_successful_tier = event.tier
                    else:
                        self._last_successful_tier = None

            return await self._coordinator._complete_session_request(
                request,
                policy_snapshot=self._policy_snapshot,
                escalated=escalated,
                event_observer=observe_tier,
            )

    def request_escalation(
        self,
        request: ModelEscalationRequest,
        *,
        phase: str,
        task_id: str | None = None,
        request_id: str | None = None,
    ) -> bool:
        """Accept at most one local-to-cloud semantic escalation.

        Returns True only when the next request in this session will
        continue on the cloud tier.
        """
        if not isinstance(request, ModelEscalationRequest):
            raise TypeError(
                "request must be a ModelEscalationRequest."
            )

        event_id = request_id if request_id is not None else uuid.uuid4().hex

        # Construct first so phase, request_id and task_id are validated
        # before any state transition occurs.
        self._emit(
            ModelEscalationEvent(
                request_id=event_id,
                task_id=task_id,
                phase=phase,
                outcome="requested",
                reason_code="model_requested_escalation",
            )
        )

        with self._state_lock:
            rejection_code = None

            if self._escalated:
                rejection_code = "already_escalated"
            elif self._policy_snapshot is ModelUsagePolicy.LOCAL_ONLY:
                rejection_code = "local_only_policy"
            elif self._policy_snapshot is ModelUsagePolicy.CLOUD_ONLY:
                rejection_code = "cloud_only_policy"
            elif self._last_successful_tier is ModelTier.CLOUD:
                rejection_code = "already_on_cloud"
            elif self._last_successful_tier is not ModelTier.LOCAL:
                rejection_code = "no_successful_local_response"
            else:
                endpoint = self._coordinator.cloud_endpoint
                if endpoint is None or not endpoint.enabled:
                    rejection_code = "cloud_unavailable"

            accepted = rejection_code is None
            if accepted:
                self._escalated = True

        self._emit(
            ModelEscalationEvent(
                request_id=event_id,
                task_id=task_id,
                phase=phase,
                outcome="accepted" if accepted else "rejected",
                reason_code=(
                    "local_capability_insufficient"
                    if accepted
                    else rejection_code
                ),
            )
        )

        return accepted
'''

TEST_SOURCE = r'''
import asyncio
import json

import pytest

from rigby2d_agent.llm_client import LLMMessage, LLMRequest, LLMResponse
from rigby2d_agent.model_escalation import (
    ModelEscalationRequest,
    JsonlModelEscalationAuditSink,
)
from rigby2d_agent.model_router import ModelEndpoint, ModelRouter
from rigby2d_agent.model_tier_coordinator import (
    ModelTier,
    ModelTierCoordinator,
    ModelTierEndpoint,
    ModelUsagePolicy,
)


LOCAL_MODEL = "qwen/qwen3-8b"
CLOUD_MODEL = "qwen/qwen3-27b"


class FakeClient:
    def __init__(self, result=None, error=None):
        self.result = result or LLMResponse(
            message=LLMMessage(role="assistant", content="OK")
        )
        self.error = error
        self.calls = 0
        self.requests = []

    async def complete(self, request):
        self.calls += 1
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return self.result


def make_request():
    return LLMRequest(
        messages=(LLMMessage(role="user", content="Continue this task."),)
    )


def make_escalation_request():
    return ModelEscalationRequest(
        reason="The local model cannot make further progress.",
        unresolved_problem="The remaining constraints are unresolved.",
        attempted_approaches=("Checked the constraints.",),
        remaining_objective="Complete the requested task.",
        context_summary="The current task context is preserved.",
    )


def make_local(client, enabled=True):
    return ModelTierEndpoint(
        tier=ModelTier.LOCAL,
        model_id=LOCAL_MODEL,
        provider="llama.cpp",
        client=client,
        enabled=enabled,
    )


def make_cloud(client, enabled=True):
    router = ModelRouter(
        primary=ModelEndpoint(
            provider="cloud-primary",
            model_id=CLOUD_MODEL,
            client=client,
        )
    )
    return ModelTierEndpoint(
        tier=ModelTier.CLOUD,
        model_id=CLOUD_MODEL,
        client=router,
        enabled=enabled,
    )


def make_coordinator(local, cloud, policy=ModelUsagePolicy.AUTO):
    return ModelTierCoordinator(
        local,
        cloud,
        usage_policy=policy,
    )


@pytest.mark.asyncio
async def test_session_starts_local_and_continues_on_cloud_after_acceptance():
    local = FakeClient(LLMResponse(
        message=LLMMessage(role="assistant", content="local response")
    ))
    cloud = FakeClient(LLMResponse(
        message=LLMMessage(role="assistant", content="cloud continuation")
    ))
    coordinator = make_coordinator(make_local(local), make_cloud(cloud))
    events = []
    session = coordinator.create_escalation_session(
        event_callback=events.append
    )
    request = make_request()

    first = await session.complete(request)
    assert first.message.content == "local response"
    assert local.calls == 1
    assert cloud.calls == 0

    accepted = session.request_escalation(
        make_escalation_request(),
        phase="execution",
        task_id="task-001",
        request_id="escalation-001",
    )
    assert accepted is True
    assert session.escalated is True

    second = await session.complete(request)
    assert second.message.content == "cloud continuation"
    assert local.calls == 1
    assert cloud.calls == 1
    assert cloud.requests[0] is request
    assert [event.outcome for event in events] == [
        "requested", "accepted"
    ]
    assert events[-1].reason_code == "local_capability_insufficient"


def test_escalation_before_successful_local_response_is_rejected():
    local = FakeClient()
    cloud = FakeClient()
    session = make_coordinator(
        make_local(local), make_cloud(cloud)
    ).create_escalation_session()

    assert session.request_escalation(
        make_escalation_request(), phase="planning"
    ) is False
    assert session.escalated is False


@pytest.mark.asyncio
async def test_local_only_session_never_escalates():
    local = FakeClient()
    cloud = FakeClient()
    session = make_coordinator(
        make_local(local),
        make_cloud(cloud),
        ModelUsagePolicy.LOCAL_ONLY,
    ).create_escalation_session()

    await session.complete(make_request())

    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is False
    assert await session.complete(make_request())
    assert local.calls == 2
    assert cloud.calls == 0


@pytest.mark.asyncio
async def test_cloud_only_session_rejects_semantic_escalation():
    local = FakeClient()
    cloud = FakeClient()
    session = make_coordinator(
        make_local(local),
        make_cloud(cloud),
        ModelUsagePolicy.CLOUD_ONLY,
    ).create_escalation_session()

    await session.complete(make_request())

    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is False
    assert local.calls == 0
    assert cloud.calls == 1


@pytest.mark.asyncio
async def test_technical_fallback_marks_session_as_already_on_cloud():
    local = FakeClient(error=TimeoutError("local timeout"))
    cloud = FakeClient()
    session = make_coordinator(
        make_local(local), make_cloud(cloud)
    ).create_escalation_session()

    await session.complete(make_request())

    assert local.calls == 1
    assert cloud.calls == 1
    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is False


@pytest.mark.asyncio
async def test_disabled_cloud_rejects_escalation():
    local = FakeClient()
    cloud = FakeClient()
    session = make_coordinator(
        make_local(local), make_cloud(cloud, enabled=False)
    ).create_escalation_session()

    await session.complete(make_request())

    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is False
    assert cloud.calls == 0


@pytest.mark.asyncio
async def test_session_accepts_only_one_escalation():
    local = FakeClient()
    cloud = FakeClient()
    session = make_coordinator(
        make_local(local), make_cloud(cloud)
    ).create_escalation_session()

    await session.complete(make_request())

    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is True
    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is False

    await session.complete(make_request())
    assert local.calls == 1
    assert cloud.calls == 1


@pytest.mark.asyncio
async def test_session_policy_is_snapshotted_at_creation():
    local = FakeClient()
    cloud = FakeClient()
    coordinator = make_coordinator(make_local(local), make_cloud(cloud))
    session = coordinator.create_escalation_session()

    coordinator.set_usage_policy(ModelUsagePolicy.CLOUD_ONLY)

    await session.complete(make_request())
    assert local.calls == 1
    assert cloud.calls == 0

    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is True
    await session.complete(make_request())
    assert cloud.calls == 1


@pytest.mark.asyncio
async def test_concurrent_sessions_have_independent_escalation_state():
    local = FakeClient()
    cloud = FakeClient()
    coordinator = make_coordinator(make_local(local), make_cloud(cloud))
    first = coordinator.create_escalation_session()
    second = coordinator.create_escalation_session()

    await first.complete(make_request())
    await second.complete(make_request())

    assert first.request_escalation(
        make_escalation_request(), phase="execution"
    ) is True

    await first.complete(make_request())
    await second.complete(make_request())

    assert local.calls == 3
    assert cloud.calls == 1
    assert first.escalated is True
    assert second.escalated is False


@pytest.mark.asyncio
async def test_escalation_audit_sink_failure_does_not_change_session():
    local = FakeClient()
    cloud = FakeClient()
    coordinator = make_coordinator(make_local(local), make_cloud(cloud))

    def broken_sink(event):
        raise OSError("audit unavailable")

    session = coordinator.create_escalation_session(
        event_callback=broken_sink
    )
    await session.complete(make_request())

    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is True
    await session.complete(make_request())

    assert local.calls == 1
    assert cloud.calls == 1


def test_async_escalation_callback_is_rejected():
    async def callback(event):
        return None

    coordinator = make_coordinator(make_local(FakeClient()), None)

    with pytest.raises(TypeError, match="synchronous"):
        coordinator.create_escalation_session(event_callback=callback)


@pytest.mark.asyncio
async def test_escalation_audit_contains_no_prompt_or_context(tmp_path):
    local = FakeClient()
    cloud = FakeClient()
    path = tmp_path / "escalation.jsonl"
    sink = JsonlModelEscalationAuditSink(path)
    session = make_coordinator(
        make_local(local), make_cloud(cloud)
    ).create_escalation_session(event_callback=sink)

    await session.complete(make_request())
    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is True

    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(records) == 2
    assert records[0]["outcome"] == "requested"
    assert records[1]["outcome"] == "accepted"
    assert "context_summary" not in records[0]
    assert "unresolved_problem" not in records[0]
    assert "prompt" not in records[0]


@pytest.mark.asyncio
async def test_cancelled_local_request_cannot_be_escalated():
    class CancelledClient:
        async def complete(self, request):
            raise asyncio.CancelledError()

    session = make_coordinator(
        make_local(CancelledClient()), make_cloud(FakeClient())
    ).create_escalation_session()

    with pytest.raises(asyncio.CancelledError):
        await session.complete(make_request())

    assert session.request_escalation(
        make_escalation_request(), phase="execution"
    ) is False
'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    require(count == 1, f"{label}: expected one anchor, found {count}.")
    return source.replace(old, new, 1)


def main() -> int:
    require(ROOT.is_dir(), f"Project not found: {ROOT}")
    require(COORDINATOR.is_file(), f"Coordinator missing: {COORDINATOR}")
    require(not SESSION.exists(), f"Refusing to overwrite: {SESSION}")
    require(not TESTS.exists(), f"Refusing to overwrite: {TESTS}")

    original_raw = COORDINATOR.read_bytes()
    had_bom = original_raw.startswith(b"\xef\xbb\xbf")
    newline = b"\r\n" if b"\r\n" in original_raw else b"\n"
    original_text = original_raw.decode("utf-8-sig")
    normalized = original_text.replace("\r\n", "\n")

    # Replace the event emitter with one that can safely notify a
    # request-scoped observer without sharing state between requests.
    emit_start = normalized.index(
        "    def _emit(self, event: ModelTierEvent) -> None:"
    )
    emit_end = normalized.index(
        "    async def _call_cloud(",
        emit_start,
    )

    new_emit = '''    def _emit(
        self,
        event: ModelTierEvent,
        *,
        observer: Callable[[ModelTierEvent], None] | None = None,
    ) -> None:
        """Emit audit and request-scoped events without changing semantics."""
        for callback in (self._event_callback, observer):
            if callback is None:
                continue

            try:
                result = callback(event)
                if inspect.isawaitable(result):
                    close = getattr(result, "close", None)
                    if callable(close):
                        close()
                    raise TypeError(
                        "event callbacks must be synchronous and return None."
                    )
            except Exception:
                # Observability failures must not affect model execution.
                continue

'''
    normalized = (
        normalized[:emit_start]
        + new_emit
        + normalized[emit_end:]
    )

    factory_anchor = '''    @property
    def usage_policy(self) -> ModelUsagePolicy:
'''
    factory_method = '''    def create_escalation_session(self, *, event_callback=None):
        """Create an isolated task-scoped semantic escalation session."""
        from rigby2d_agent.model_escalation_session import (
            ModelEscalationSession,
        )

        return ModelEscalationSession(
            self,
            policy_snapshot=self._get_policy_snapshot(),
            event_callback=event_callback,
        )

'''
    normalized = replace_once(
        normalized,
        factory_anchor,
        factory_method + factory_anchor,
        "session factory insertion",
    )

    complete_start = normalized.index(
        "    async def complete(self, request: LLMRequest) -> LLMResponse:"
    )
    complete_prefix = normalized[:complete_start]
    complete_body = normalized[complete_start:]

    complete_body = replace_once(
        complete_body,
        "    async def complete(self, request: LLMRequest) -> LLMResponse:",
        '''    async def _complete_session_request(
        self,
        request: LLMRequest,
        *,
        policy_snapshot: ModelUsagePolicy,
        escalated: bool,
        event_observer: Callable[[ModelTierEvent], None] | None = None,
    ) -> LLMResponse:
        """Execute one request under a task-scoped policy snapshot."""
        return await self.complete(
            request,
            _policy_snapshot=policy_snapshot,
            _escalated=escalated,
            _event_observer=event_observer,
        )

    async def complete(
        self,
        request: LLMRequest,
        *,
        _policy_snapshot: ModelUsagePolicy | None = None,
        _escalated: bool = False,
        _event_observer: Callable[[ModelTierEvent], None] | None = None,
    ) -> LLMResponse:''',
        "complete method signature",
    )

    complete_body = replace_once(
        complete_body,
        '''        # Snapshot exactly once. Never hold the policy lock across an await.
        policy = self._get_policy_snapshot()

        if not isinstance(request, LLMRequest):
            raise TypeError("request must be an LLMRequest.")

        request_id = uuid.uuid4().hex

        local = self._local
        cloud = self._cloud
''',
        '''        # A session supplies its immutable policy snapshot. Ordinary
        # callers snapshot the current coordinator policy exactly once.
        policy = (
            self._get_policy_snapshot()
            if _policy_snapshot is None
            else _policy_snapshot
        )

        if not isinstance(policy, ModelUsagePolicy):
            raise TypeError("policy snapshot must be a ModelUsagePolicy.")

        if not isinstance(_escalated, bool):
            raise TypeError("_escalated must be bool.")

        if not isinstance(request, LLMRequest):
            raise TypeError("request must be an LLMRequest.")

        request_id = uuid.uuid4().hex

        def emit(event: ModelTierEvent) -> None:
            self._emit(event, observer=_event_observer)

        local = self._local
        cloud = self._cloud

        if _escalated:
            if policy is not ModelUsagePolicy.AUTO:
                raise ModelTierConfigurationError(
                    "Semantic escalation requires the AUTO policy."
                )

            return await self._call_cloud(
                request,
                request_id=request_id,
                fallback_reason="semantic_model_escalation",
            )
''',
        "complete method policy and request setup",
    )

    complete_body = complete_body.replace("self._emit(", "emit(")
    complete_body = complete_body.replace(
        "def emit(event: ModelTierEvent) -> None:\n            emit(event, observer=_event_observer)",
        "def emit(event: ModelTierEvent) -> None:\n            self._emit(event, observer=_event_observer)",
    )
    normalized = complete_prefix + complete_body

    # Ensure our internal observer call was not accidentally rewritten.
    require(
        "self._emit(event, observer=_event_observer)" in normalized,
        "Request-scoped observer wiring was not preserved.",
    )
    require(
        normalized.count("async def complete(") == 1,
        "Expected exactly one public complete method.",
    )

    coordinator_new = normalized.encode("utf-8")
    if had_bom:
        coordinator_new = b"\xef\xbb\xbf" + coordinator_new
    coordinator_new = coordinator_new.replace(b"\n", newline)

    # Syntax-check all proposed source before touching project files.
    ast.parse(normalized, filename=str(COORDINATOR))
    ast.parse(SESSION_SOURCE, filename=str(SESSION))
    ast.parse(TEST_SOURCE, filename=str(TESTS))

    print("V3.2-B PATCH PREFLIGHT")
    print("Coordinator before:", sha256(original_raw))
    print("Coordinator after :", sha256(coordinator_new))
    print("Session source SHA :", sha256(SESSION_SOURCE.encode("utf-8")))
    print("Test source SHA    :", sha256(TEST_SOURCE.encode("utf-8")))
    print("Backup target      :", BACKUP)
    print()

    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    require(not BACKUP.exists(), f"Backup already exists: {BACKUP}")
    BACKUP.mkdir()

    shutil.copy2(COORDINATOR, BACKUP / COORDINATOR.name)
    created = []

    try:
        COORDINATOR.write_bytes(coordinator_new)

        SESSION.write_text(
            SESSION_SOURCE.lstrip("\n"),
            encoding="utf-8",
            newline="",
        )
        created.append(SESSION)

        TESTS.write_text(
            TEST_SOURCE.lstrip("\n"),
            encoding="utf-8",
            newline="",
        )
        created.append(TESTS)

        # Verify exact post-write hashes and syntax.
        require(
            sha256(COORDINATOR.read_bytes()) == sha256(coordinator_new),
            "Coordinator SHA256 mismatch after write.",
        )
        ast.parse(
            COORDINATOR.read_text(encoding="utf-8-sig"),
            filename=str(COORDINATOR),
        )
        ast.parse(
            SESSION.read_text(encoding="utf-8"),
            filename=str(SESSION),
        )
        ast.parse(
            TESTS.read_text(encoding="utf-8"),
            filename=str(TESTS),
        )

        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTEST_ADDOPTS"] = (
            env.get("PYTEST_ADDOPTS", "") + " -p no:cacheprovider"
        ).strip()

        targeted = [
            sys.executable, "-m", "pytest", "-q",
            "tests/test_model_escalation.py",
            "tests/test_model_escalation_session.py",
            "tests/test_model_tier_coordinator.py",
        ]
        print("RUN TARGETED TESTS")
        result = subprocess.run(
            targeted,
            cwd=ROOT,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        print(result.stdout)
        require(result.returncode == 0, "Targeted tests failed.")

        print("\nRUN FULL TEST SUITE")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
            cwd=ROOT,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        print(result.stdout)
        require(result.returncode == 0, "Full test suite failed.")

        print("\nRUN GIT DIFF CHECK")
        result = subprocess.run(
            ["git", "diff", "--check"],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        print(result.stdout)
        require(result.returncode == 0, "git diff --check failed.")

        print("\nFINAL FILE HASHES")
        for path in (COORDINATOR, SESSION, TESTS):
            print(sha256(path.read_bytes()), path.relative_to(ROOT))

        status = subprocess.run(
            ["git", "status", "--short"],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        print("\nGIT STATUS (read-only)")
        print(status.stdout)

        print("\nPATCH RESULT: SUCCESS")
        print("Backup retained:", BACKUP)
        print("No staging, commit, reset, or cleanup was performed.")
        return 0

    except BaseException:
        print("\nPATCH FAILED; RESTORING ORIGINAL STATE")
        traceback.print_exc()

        COORDINATOR.write_bytes(original_raw)

        for path in reversed(created):
            if path.exists():
                path.unlink()

        # Verify rollback.
        require(
            sha256(COORDINATOR.read_bytes()) == sha256(original_raw),
            "ROLLBACK VERIFICATION FAILED: coordinator hash mismatch.",
        )
        require(not SESSION.exists(), "Rollback left the session file behind.")
        require(not TESTS.exists(), "Rollback left the test file behind.")

        print("Rollback verified.")
        print("Original coordinator SHA256:", sha256(original_raw))
        print("Backup retained:", BACKUP)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
