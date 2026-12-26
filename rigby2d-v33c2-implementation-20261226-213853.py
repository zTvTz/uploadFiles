from pathlib import Path
import hashlib
import shutil
import subprocess
import sys
import traceback
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUTPUT = Path(r"D:\杂物\uploadFiles")
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
BACKUP = PROJECT / "backups" / f"v33c2-implementation-{STAMP}"
REPORT = OUTPUT / f"rigby2d-v33c2-implementation-{STAMP}.txt"

BASELINES = {
    "src/rigby2d_agent/execution_controller.py":
        "8ce0305305fcea771fd1e48d34c4c12a57881edee28140c10004cbf6f95a4d7b",
    "src/rigby2d_agent/model_escalation_session.py":
        "367c0f1602c7bd8c591d6c02d0e721d43d96030cb75ac5bc9829701e28c1bd3b",
    "src/rigby2d_agent/model_escalation_handoff.py":
        "28a87953065c8a6b3049eaa5972b7eda95a421b1f67023f748cbf693a196efd8",
    "tests/test_execution_controller.py":
        "6fffd8fffab809fb41a19aac817b2ea88fe06e01b2f6d1f30c426da0e171f61a",
    "tests/test_model_escalation_session.py":
        "2ac597c904815e734d063feb16e90fca9b25b1ba234e0c93a80d5007698ffaec",
    "tests/test_model_escalation_handoff.py":
        "20eff2cd11a4b79590362767c0858917409054d3284e065940b1e1e1969fb097",
}

MODIFIED = [
    "src/rigby2d_agent/execution_controller.py",
    "src/rigby2d_agent/model_escalation_session.py",
    "src/rigby2d_agent/model_escalation_handoff.py",
    "tests/test_execution_controller.py",
    "tests/test_model_escalation_session.py",
    "tests/test_model_escalation_handoff.py",
]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one anchor, found {count}"
        )
    return text.replace(old, new, 1)

def write(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")

def main():
    log = []
    originals = {}
    changed = []
    rollback_ok = True

    def note(value):
        log.append(str(value))
        print(value)

    try:
        note("V3.3-C2 IMPLEMENTATION")
        note(f"Project: {PROJECT}")
        note(f"Backup: {BACKUP}")

        # Verify all six exact source baselines before any modification.
        for relative, expected in BASELINES.items():
            path = PROJECT / relative
            if not path.is_file():
                raise RuntimeError(f"Missing baseline file: {relative}")
            actual = sha(path)
            note(f"BASELINE {relative}: {actual}")
            if actual != expected:
                raise RuntimeError(
                    f"Baseline mismatch for {relative}; expected {expected}, got {actual}"
                )

        for relative in MODIFIED:
            path = PROJECT / relative
            originals[relative] = path.read_bytes()

        BACKUP.mkdir(parents=True, exist_ok=False)
        for relative in MODIFIED:
            destination = BACKUP / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PROJECT / relative, destination)

        # ---- handoff store: non-throwing absence lookup, strict corruption ----
        rel = "src/rigby2d_agent/model_escalation_handoff.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        anchor = '''    def load(self, *, task_id: str, step_id: str, plan_revision: int = 1) -> ModelEscalationHandoff:
        path = self._path(task_id, step_id, plan_revision)
        with _file_lock(path):
            return self._read_unlocked(path, task_id, step_id)
'''
        addition = anchor + '''
    def load_if_exists(
        self, *, task_id: str, step_id: str, plan_revision: int = 1
    ) -> ModelEscalationHandoff | None:
        """Return None only when no handoff file exists.

        Existing but malformed records remain hard errors. A dangling
        symlink is not treated as an absent record.
        """
        path = self._path(task_id, step_id, plan_revision)
        with _file_lock(path):
            if not path.exists() and not path.is_symlink():
                return None
            return self._read_unlocked(path, task_id, step_id)
'''
        text = replace_once(text, anchor, addition, "handoff load insertion")
        write(path, text)
        changed.append(rel)
        note("PATCHED handoff store load_if_exists")

        # ---- session: strict policy validation and durable-state restoration ----
        rel = "src/rigby2d_agent/model_escalation_session.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")

        anchor = '''        self._last_successful_tier: ModelTier | None = None
        self._escalated = False
'''
        addition = '''        self._last_successful_tier: ModelTier | None = None
        self._escalated = False
        self._restored_request: ModelEscalationRequest | None = None
'''
        text = replace_once(text, anchor, addition, "session state insertion")

        anchor = '''    def request_escalation(
        self,
        request: ModelEscalationRequest,
'''
        methods = '''    @property
    def restored_request(self) -> ModelEscalationRequest | None:
        with self._state_lock:
            return self._restored_request

    def _validate_restore_unlocked(self) -> None:
        if self._escalated:
            raise RuntimeError("Session has already been escalated.")
        if self._policy_snapshot is not ModelUsagePolicy.AUTO:
            raise RuntimeError(
                "Persisted escalation recovery requires AUTO policy."
            )
        endpoint = self._coordinator.cloud_endpoint
        if endpoint is None or not endpoint.enabled:
            raise RuntimeError(
                "Persisted escalation recovery requires an enabled cloud endpoint."
            )

    def validate_escalation_restore(self) -> bool:
        """Check restore eligibility without changing session state."""
        with self._state_lock:
            self._validate_restore_unlocked()
        return True

    def restore_escalation(
        self,
        request: ModelEscalationRequest,
        *,
        phase: str,
        task_id: str | None = None,
        request_id: str | None = None,
    ) -> bool:
        """Restore an accepted handoff into a newly created session.

        This does not replay a local request or invoke a model endpoint.
        """
        if not isinstance(request, ModelEscalationRequest):
            raise TypeError("request must be a ModelEscalationRequest.")

        event_id = request_id if request_id is not None else uuid.uuid4().hex

        # Validate event metadata before mutating the session.
        requested_event = ModelEscalationEvent(
            request_id=event_id,
            task_id=task_id,
            phase=phase,
            outcome="requested",
            reason_code="persisted_handoff_recovery",
        )
        accepted_event = ModelEscalationEvent(
            request_id=event_id,
            task_id=task_id,
            phase=phase,
            outcome="accepted",
            reason_code="persisted_handoff_recovery",
        )

        with self._state_lock:
            self._validate_restore_unlocked()
            self._restored_request = request
            self._escalated = True

        self._emit(requested_event)
        self._emit(accepted_event)
        return True

'''
        text = replace_once(
            text, anchor, methods + anchor, "session restore methods insertion"
        )
        write(path, text)
        changed.append(rel)
        note("PATCHED real ModelEscalationSession restore API")

        # ---- controller: dependencies, safe handoff claim and prompt context ----
        rel = "src/rigby2d_agent/execution_controller.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")

        text = replace_once(
            text,
            "import json\n",
            "import json\nimport uuid\n",
            "controller uuid import",
        )

        anchor = '''            if not callable(getattr(handoff_store, 'create', None)):
                raise ExecutionControllerError(
                    'handoff_store.create is required.'
                )
'''
        addition = anchor + '''            for method_name in (
                "load_if_exists",
                "claim",
                "reclaim_expired",
            ):
                if not callable(getattr(handoff_store, method_name, None)):
                    raise ExecutionControllerError(
                        f"handoff_store.{method_name} is required."
                    )
'''
        text = replace_once(text, anchor, addition, "handoff dependency validation")

        anchor = '''    async def _resume_unlocked(
'''
        helper = '''    def _restore_resume_handoff(
        self,
        *,
        task_id,
        plan,
        state,
        state_steps,
        escalation_session,
    ):
        """Load and claim at most one active handoff after resume authorization."""
        if self.handoff_store is None:
            return None

        candidates = []
        for step in plan.steps:
            record = self.handoff_store.load_if_exists(
                task_id=task_id,
                step_id=step.step_id,
                plan_revision=plan.revision,
            )
            if record is not None and record.status in {"pending", "claimed"}:
                candidates.append((step, record))

        if not candidates:
            return None

        if len(candidates) != 1:
            raise ExecutionControllerError(
                "Multiple active escalation handoffs exist for this task; recovery is blocked."
            )

        step, record = candidates[0]
        first_incomplete = next(
            (
                item for item in plan.steps
                if state_steps[item.step_id]["status"] != "completed"
            ),
            None,
        )
        if first_incomplete is None or first_incomplete.step_id != step.step_id:
            raise ExecutionControllerError(
                "Active escalation handoff does not match the first incomplete plan step."
            )

        source_revision = record.source_task_revision
        if (
            isinstance(source_revision, bool)
            or not isinstance(source_revision, int)
            or source_revision < 0
            or source_revision > state.revision
        ):
            raise ExecutionControllerError(
                "Handoff source TaskState revision is invalid or from the future."
            )

        if escalation_session is None:
            raise ExecutionControllerError(
                "An active handoff requires a real escalation session; no claim was taken."
            )

        validator = getattr(
            escalation_session, "validate_escalation_restore", None
        )
        restorer = getattr(
            escalation_session, "restore_escalation", None
        )
        if not callable(validator) or not callable(restorer):
            raise ExecutionControllerError(
                "Escalation session does not support safe persisted-handoff recovery."
            )

        # Validate policy and cloud availability before claiming the lease.
        validator()

        claim_id = uuid.uuid4().hex
        common = {
            "task_id": task_id,
            "step_id": step.step_id,
            "plan_revision": plan.revision,
            "expected_revision": record.revision,
            "claim_id": claim_id,
        }

        if record.status == "pending":
            claimed = self.handoff_store.claim(**common)
        elif record.status == "claimed":
            if record.schema_version != "1.1" or record.claim_expires_at is None:
                raise ExecutionControllerError(
                    "Legacy claimed handoff requires manual intervention."
                )
            # The store checks expiry using its own clock and performs the
            # fencing-token increment atomically. An unexpired lease fails closed.
            claimed = self.handoff_store.reclaim_expired(**common)
        else:
            return None

        # If restoration fails after claiming, leave the lease to expire.
        # Do not abandon a potentially recoverable handoff.
        restorer(
            claimed.request,
            phase=claimed.phase,
            task_id=claimed.task_id,
            request_id=claimed.handoff_id,
        )
        return claimed

'''
        text = replace_once(
            text, anchor, helper + anchor, "controller recovery helper insertion"
        )

        anchor = '''        # Authorization checks have completed before session creation.
        escalation_session = self._create_escalation_session()

        reports = []
'''
        replacement = '''        # Authorization checks have completed before session creation.
        escalation_session = self._create_escalation_session()
        restored_handoff = self._restore_resume_handoff(
            task_id=task_id,
            plan=plan,
            state=state,
            state_steps=state_steps,
            escalation_session=escalation_session,
        )

        reports = []
'''
        text = replace_once(
            text, anchor, replacement, "post-authorization recovery insertion"
        )

        anchor = '''                system_prompt = self._step_prompt(
                    definition,
                    plan,
                    step,
                    completed_context,
                )

                result = await loop.run(
'''
        replacement = '''                system_prompt = self._step_prompt(
                    definition,
                    plan,
                    step,
                    completed_context,
                )

                if (
                    restored_handoff is not None
                    and restored_handoff.step_id == step.step_id
                ):
                    request = restored_handoff.request
                    handoff_context = {
                        "handoff_id": restored_handoff.handoff_id,
                        "phase": restored_handoff.phase,
                        "reason": request.reason,
                        "unresolved_problem": request.unresolved_problem,
                        "attempted_approaches": list(
                            request.attempted_approaches
                        ),
                        "remaining_objective": request.remaining_objective,
                        "context_summary": request.context_summary,
                    }
                    system_prompt += (
                        "\\\\n\\\\nPersisted model-escalation handoff context "
                        "(validated structured summary; do not repeat completed "
                        "tool calls):\\\\n"
                        + json.dumps(
                            handoff_context,
                            ensure_ascii=False,
                            allow_nan=False,
                        )
                    )

                result = await loop.run(
'''
        text = replace_once(
            text, anchor, replacement, "resume prompt context insertion"
        )
        write(path, text)
        changed.append(rel)
        note("PATCHED controller post-authorization handoff recovery")

        # ---- regression tests: real session restore ----
        rel = "tests/test_model_escalation_session.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        text += '''

def test_real_session_restores_persisted_escalation_without_local_replay():
    local = FakeClient()
    cloud = FakeClient()
    coordinator = make_coordinator(make_local(local), make_cloud(cloud))
    events = []
    session = coordinator.create_escalation_session(
        event_callback=events.append
    )
    request = make_escalation_request()

    assert session.validate_escalation_restore() is True
    assert session.restore_escalation(
        request,
        phase="execution",
        task_id="task-restore",
        request_id="handoff-restore",
    ) is True

    assert session.escalated is True
    assert session.restored_request == request
    assert local.calls == 0
    assert cloud.calls == 0
    assert [item.outcome for item in events] == ["requested", "accepted"]

    import asyncio
    asyncio.run(session.complete(make_request()))
    assert local.calls == 0
    assert cloud.calls == 1


@pytest.mark.parametrize(
    "policy,cloud_enabled",
    [
        (ModelUsagePolicy.LOCAL_ONLY, True),
        (ModelUsagePolicy.CLOUD_ONLY, True),
        (ModelUsagePolicy.AUTO, False),
    ],
)
def test_real_session_rejects_unsafe_persisted_restore(policy, cloud_enabled):
    coordinator = make_coordinator(
        make_local(FakeClient()),
        make_cloud(FakeClient(), enabled=cloud_enabled),
        policy,
    )
    session = coordinator.create_escalation_session()

    with pytest.raises(RuntimeError):
        session.validate_escalation_restore()

    with pytest.raises(RuntimeError):
        session.restore_escalation(
            make_escalation_request(),
            phase="execution",
            task_id="task-restore-rejected",
        )

    assert session.escalated is False
'''
        write(path, text)
        changed.append(rel)
        note("ADDED real-session recovery and policy regression tests")

        # ---- regression tests: handoff absence and corruption ----
        rel = "tests/test_model_escalation_handoff.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        text += '''

def test_load_if_exists_distinguishes_absence_from_corruption(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)

    assert store.load_if_exists(
        task_id="task-v33",
        step_id="step-alpha",
        plan_revision=1,
    ) is None

    create(store)
    path = next(tmp_path.glob("task-v33-*.json"))
    path.write_text('{"schema_version":', encoding="utf-8")

    with pytest.raises(ModelEscalationHandoffError):
        store.load_if_exists(
            task_id="task-v33",
            step_id="step-alpha",
            plan_revision=1,
        )
'''
        write(path, text)
        changed.append(rel)
        note("ADDED handoff absence/corruption regression test")

        # ---- controller tests: post-auth claim and context injection ----
        rel = "tests/test_execution_controller.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        text += '''

def test_resume_claims_pending_handoff_and_injects_context_after_authorization(
    tmp_path,
):
    from rigby2d_agent.model_escalation import ModelEscalationRequest
    from rigby2d_agent.model_escalation_handoff import (
        ModelEscalationHandoffStore,
    )

    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)

    handoff_store = ModelEscalationHandoffStore(tmp_path / "handoffs")
    request = ModelEscalationRequest(
        reason="Local model cannot resolve the remaining dependency.",
        unresolved_problem="The resumed step needs a cloud continuation.",
        attempted_approaches=("Inspected the local dependency graph.",),
        remaining_objective="Complete the second step.",
        context_summary="The first step is already complete; do not replay it.",
    )
    handoff_store.create(
        task_id=task_id,
        step_id="second",
        plan_revision=plan.revision,
        source_task_revision=state.revision,
        request=request,
        phase="execution",
    )

    class RestorableSession:
        def __init__(self):
            self.escalated = False
            self.request = None

        def validate_escalation_restore(self):
            return True

        def restore_escalation(
            self, request, *, phase, task_id=None, request_id=None
        ):
            self.escalated = True
            self.request = request
            self.phase = phase
            self.task_id = task_id
            self.request_id = request_id
            return True

    session = RestorableSession()
    prompts = []

    class CapturingLoop:
        def __init__(self, options):
            self.options = options

        async def run(self, task, system_prompt):
            prompts.append(system_prompt)
            callback = self.options["event_callback"]
            marker = object()
            await callback("started", marker)
            await callback("succeeded", marker)
            return FakeResult()

    def factory(**options):
        return CapturingLoop(options)

    instance, _ = controller(
        factory=factory,
        task_state_store=store,
        handoff_store=handoff_store,
    )
    instance._create_escalation_session = lambda: session

    report = run(instance.resume(task_id))

    claimed = handoff_store.load(
        task_id=task_id,
        step_id="second",
        plan_revision=plan.revision,
    )

    assert report.status == "needs_review"
    assert claimed.status == "claimed"
    assert claimed.claim_id
    assert claimed.fencing_token == 1
    assert session.escalated is True
    assert session.request == request
    assert session.phase == "execution"
    assert len(prompts) == 1
    assert "Persisted model-escalation handoff context" in prompts[0]
    assert "The resumed step needs a cloud continuation." in prompts[0]
    assert "do not replay it" in prompts[0]


def test_resume_authorization_failure_does_not_load_or_claim_handoff(tmp_path):
    from rigby2d_agent.model_escalation_handoff import (
        ModelEscalationHandoffStore,
    )

    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)

    class SpyStore:
        def __init__(self):
            self.inner = ModelEscalationHandoffStore(tmp_path / "handoffs")
            self.loads = 0
            self.claims = 0

        def create(self, **kwargs):
            return self.inner.create(**kwargs)

        def load_if_exists(self, **kwargs):
            self.loads += 1
            return self.inner.load_if_exists(**kwargs)

        def claim(self, **kwargs):
            self.claims += 1
            return self.inner.claim(**kwargs)

        def reclaim_expired(self, **kwargs):
            return self.inner.reclaim_expired(**kwargs)

    spy = SpyStore()
    instance, _ = controller(
        task_state_store=store,
        handoff_store=spy,
    )

    with pytest.raises(ExecutionControllerError):
        run(instance.resume(task_id))

    assert spy.loads == 0
    assert spy.claims == 0


def test_resume_rejects_multiple_active_handoffs_without_claiming(tmp_path):
    from rigby2d_agent.model_escalation import ModelEscalationRequest
    from rigby2d_agent.model_escalation_handoff import (
        ModelEscalationHandoffStore,
    )

    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)

    handoff_store = ModelEscalationHandoffStore(tmp_path / "handoffs")
    request = ModelEscalationRequest(
        reason="Local model cannot proceed.",
        unresolved_problem="Recovery ambiguity.",
        attempted_approaches=("Reviewed prior context.",),
        remaining_objective="Continue safely.",
        context_summary="No tools should be replayed automatically.",
    )
    for step_id in ("first", "second"):
        handoff_store.create(
            task_id=task_id,
            step_id=step_id,
            plan_revision=plan.revision,
            source_task_revision=state.revision,
            request=request,
            phase="execution",
        )

    class RestorableSession:
        def validate_escalation_restore(self):
            return True

        def restore_escalation(self, *args, **kwargs):
            raise AssertionError("Must not restore ambiguous handoffs.")

    instance, _ = controller(
        task_state_store=store,
        handoff_store=handoff_store,
    )
    instance._create_escalation_session = lambda: RestorableSession()

    with pytest.raises(
        ExecutionControllerError,
        match="Multiple active",
    ):
        run(instance.resume(task_id))

    for step_id in ("first", "second"):
        record = handoff_store.load(
            task_id=task_id,
            step_id=step_id,
            plan_revision=plan.revision,
        )
        assert record.status == "pending"
'''
        write(path, text)
        changed.append(rel)
        note("ADDED controller authorization, claim and prompt-context tests")

        # Syntax check and focused tests.
        python = PROJECT / ".venv" / "Scripts" / "python.exe"
        compile_result = subprocess.run(
            [str(python), "-m", "compileall", "-q",
             str(PROJECT / "src/rigby2d_agent"),
             str(PROJECT / "tests")],
            cwd=PROJECT, text=True, capture_output=True,
        )
        note(f"COMPILEALL_EXIT: {compile_result.returncode}")
        if compile_result.stdout:
            note(compile_result.stdout)
        if compile_result.stderr:
            note(compile_result.stderr)
        if compile_result.returncode:
            raise RuntimeError("compileall failed")

        targeted = subprocess.run(
            [str(python), "-m", "pytest", "-q",
             "tests/test_model_escalation_session.py",
             "tests/test_model_escalation_handoff.py",
             "tests/test_execution_controller.py"],
            cwd=PROJECT, text=True, capture_output=True,
        )
        note("TARGETED_TESTS:")
        note(targeted.stdout)
        if targeted.stderr:
            note(targeted.stderr)
        if targeted.returncode:
            raise RuntimeError("Targeted tests failed")

        full = subprocess.run(
            [str(python), "-m", "pytest", "-q"],
            cwd=PROJECT, text=True, capture_output=True,
        )
        note("FULL_TEST_SUITE:")
        note(full.stdout)
        if full.stderr:
            note(full.stderr)
        if full.returncode:
            raise RuntimeError("Full test suite failed")

        # Final syntax/hash evidence for modified files.
        for relative in MODIFIED:
            actual = sha(PROJECT / relative)
            note(f"FINAL_SHA256 {relative}: {actual}")

        diff = subprocess.run(
            ["git", "diff", "--check"],
            cwd=PROJECT, text=True, capture_output=True,
        )
        note(f"GIT_DIFF_CHECK_EXIT: {diff.returncode}")
        if diff.stdout:
            note(diff.stdout)
        if diff.stderr:
            note(diff.stderr)
        if diff.returncode:
            raise RuntimeError("git diff --check failed")

        note("PATCH_RESULT: PASS")
        note(f"BACKUP: {BACKUP}")
        note("PROJECT_FILES_MODIFIED: " + ", ".join(changed))

    except Exception as exc:
        note("PATCH_RESULT: FAIL")
        note(f"ERROR: {type(exc).__name__}: {exc}")
        note(traceback.format_exc())

        if originals:
            note("ROLLBACK: START")
            for relative, content in originals.items():
                try:
                    target = PROJECT / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(content)
                    if target.read_bytes() != content:
                        rollback_ok = False
                except Exception as rollback_exc:
                    rollback_ok = False
                    note(f"ROLLBACK_ERROR {relative}: {rollback_exc}")

            note(f"ROLLBACK_OK: {rollback_ok}")
            if not rollback_ok:
                note("CRITICAL: Automatic rollback could not be fully verified.")
        raise

    finally:
        OUTPUT.mkdir(parents=True, exist_ok=True)
        REPORT.write_text("\n".join(log) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()