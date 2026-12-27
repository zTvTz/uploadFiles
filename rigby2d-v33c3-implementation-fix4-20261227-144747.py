from pathlib import Path
import ast
import asyncio
import hashlib
import shutil
import subprocess
import sys
import traceback
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUTPUT = Path(r"D:\杂物\uploadFiles")
STAMP = Path(__file__).stem.rsplit("-", 1)[-1]
REPORT = OUTPUT / f"rigby2d-v33c3-implementation-fix-{STAMP}.txt"

FILES = {
    "src/rigby2d_agent/execution_controller.py":
        "301a473d58e71912d22781a5780b1a6cd86353ae85bbf02f0395cf84a7e8eee9",
    "tests/test_execution_controller.py":
        "d0b10f73308d1fd23f963d0bf67a17276648aa95cd09f94b1df2cc2b047b42f5",
}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(args):
    p = subprocess.run(
        args, cwd=str(PROJECT), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8", errors="replace",
    )
    return p.returncode, p.stdout

def once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected 1 match, got {count}")
    return source.replace(old, new, 1)

def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    log = []
    paths = {k: PROJECT / k for k in FILES}
    backups = {}
    changed = []

    def say(x=""):
        log.append(str(x))

    try:
        say("V3.3-C3 CORRECTED IMPLEMENTATION")
        say(f"Time: {datetime.now().isoformat(timespec='seconds')}")
        say(f"Project: {PROJECT}")

        for name, path in paths.items():
            if not path.is_file():
                raise RuntimeError(f"Missing file: {name}")
            actual = sha(path)
            say(f"BASELINE {name}")
            say(f"  expected={FILES[name]}")
            say(f"  actual={actual}")
            if actual != FILES[name]:
                raise RuntimeError(f"Baseline mismatch: {name}")

        backup_dir = PROJECT / "backups" / f"v33c3-implementation-fix-{STAMP}"
        if backup_dir.exists():
            raise RuntimeError(f"Backup already exists: {backup_dir}")
        backup_dir.mkdir(parents=True)

        for name, path in paths.items():
            backup = backup_dir / Path(name).name
            shutil.copy2(path, backup)
            backups[path] = backup

        say(f"BACKUP={backup_dir}")

        cp = paths["src/rigby2d_agent/execution_controller.py"]
        tp = paths["tests/test_execution_controller.py"]
        controller = cp.read_text(encoding="utf-8")
        tests = tp.read_text(encoding="utf-8")
        # Update only the legacy C2 test whose successful execution now
        # terminalizes the claimed handoff under C3.
        test_tree = ast.parse(tests)
        target_functions = [
            node for node in test_tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == (
                "test_resume_claims_pending_handoff_and_injects_context_after_authorization"
            )
        ]
        if len(target_functions) != 1:
            raise RuntimeError(
                "Expected exactly one legacy C2 resume test; "
                f"found {len(target_functions)}"
            )

        target = target_functions[0]
        test_lines = tests.splitlines(keepends=True)
        segment = test_lines[target.lineno - 1:target.end_lineno]

        old_assertion = '    assert claimed.status == "claimed"'
        new_assertion = '    assert claimed.status == "completed"'

        matching = [
            i for i, line in enumerate(segment)
            if line.rstrip("\r\n") == old_assertion
        ]
        if len(matching) != 1:
            raise RuntimeError(
                "Expected exactly one claimed-status assertion "
                f"inside legacy test; found {len(matching)}"
            )

        index = matching[0]
        ending = "\r\n" if segment[index].endswith("\r\n") else "\n"
        segment[index] = new_assertion + ending

        test_lines[target.lineno - 1:target.end_lineno] = segment
        tests = "".join(test_lines)
        say("LEGACY_C2_EXPECTATION_UPDATED=True")
        # Ensure the new lease helper has its asyncio dependency.
        controller_tree = ast.parse(controller)
        has_asyncio = any(
            isinstance(node, ast.Import)
            and any(alias.name == "asyncio" for alias in node.names)
            or isinstance(node, ast.ImportFrom)
            and node.module == "asyncio"
            for node in ast.walk(controller_tree)
        )
        if not has_asyncio:
            lines = controller.splitlines(keepends=True)
            insert_after = 0
            for node in controller_tree.body:
                is_docstring = (
                    isinstance(node, ast.Expr)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                    and node is controller_tree.body[0]
                )
                is_future = (
                    isinstance(node, ast.ImportFrom)
                    and node.module == "__future__"
                )
                if is_docstring or is_future:
                    insert_after = max(insert_after, node.end_lineno)
            lines.insert(insert_after, "import asyncio\n")
            controller = "".join(lines)
            say("ASYNCIO_IMPORT_ADDED=True")
        else:
            say("ASYNCIO_IMPORT_ALREADY_PRESENT=True")

        # Surface the controller's captured failure details in regression
        # assertion output, rather than reporting only status='blocked'.
        tests = tests.replace(
            'assert report.status == "needs_review"',
            'assert report.status == "needs_review", report.errors',
        )

        # Check lifecycle APIs only after authorization and restore-policy
        # validation, and before taking the claim.
        old = '''        # Validate policy and cloud availability before claiming the lease.
        validator()

        claim_id = uuid.uuid4().hex'''
        new = '''        # Validate policy and cloud availability before claiming the lease.
        validator()

        # Preserve the original constructor contract. Stores used only by
        # unauthorized-resume paths need not implement lease finalization.
        for method_name in ("renew_claim", "complete"):
            if not callable(getattr(self.handoff_store, method_name, None)):
                raise ExecutionControllerError(
                    f"Active handoff store requires {method_name}()."
                )

        claim_id = uuid.uuid4().hex'''
        controller = once(
            controller, old, new, "deferred handoff lifecycle validation"
        )

        # Background-independent heartbeat. The store is synchronous and
        # its file lock/CAS protects every revision update.
        anchor = '''    async def _resume_unlocked(
'''
        method = '''    async def _run_with_handoff_lease(
        self,
        *,
        loop,
        task,
        system_prompt,
        handoff,
    ):
        """Run a resumed step while maintaining its fenced lease."""
        lease_seconds = getattr(self.handoff_store, "lease_seconds", None)
        if (
            isinstance(lease_seconds, bool)
            or not isinstance(lease_seconds, (int, float))
            or lease_seconds < 5
        ):
            raise ExecutionControllerError(
                "Handoff store exposes an invalid lease duration."
            )

        revision = handoff.revision
        interval = float(lease_seconds) / 3.0
        execution = asyncio.create_task(
            loop.run(task=task, system_prompt=system_prompt)
        )

        def renew():
            nonlocal revision
            updated = self.handoff_store.renew_claim(
                task_id=handoff.task_id,
                step_id=handoff.step_id,
                plan_revision=handoff.plan_revision,
                expected_revision=revision,
                claim_id=handoff.claim_id,
                fencing_token=handoff.fencing_token,
            )
            revision = updated.revision

        try:
            while True:
                done, _ = await asyncio.wait(
                    {execution},
                    timeout=interval,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if done:
                    result = execution.result()
                    # Refresh once more immediately before TaskState
                    # completion and handoff terminalization.
                    try:
                        renew()
                    except Exception as exc:
                        raise ExecutionControllerError(
                            "Final handoff lease renewal failed."
                        ) from exc
                    return result, revision

                try:
                    renew()
                except Exception as exc:
                    execution.cancel()
                    await asyncio.gather(execution, return_exceptions=True)
                    raise ExecutionControllerError(
                        "Handoff lease renewal failed; resumed execution "
                        "was cancelled and the claim was left recoverable."
                    ) from exc
        finally:
            if not execution.done():
                execution.cancel()
                await asyncio.gather(execution, return_exceptions=True)

'''
        controller = once(
            controller, anchor, method + anchor, "lease runner insertion"
        )

        # Only the resume loop's run call is replaced.
        old = '''                result = await loop.run(
                    task=step.objective,
                    system_prompt=system_prompt,
                )'''
        new = '''                handoff_revision = None
                if (
                    restored_handoff is not None
                    and restored_handoff.step_id == step.step_id
                ):
                    result, handoff_revision = (
                        await self._run_with_handoff_lease(
                            loop=loop,
                            task=step.objective,
                            system_prompt=system_prompt,
                            handoff=restored_handoff,
                        )
                    )
                else:
                    result = await loop.run(
                        task=step.objective,
                        system_prompt=system_prompt,
                    )'''
        controller = once(
            controller, old, new, "resume loop execution replacement"
        )

        # The TaskState transition to completed occurs before this anchor.
        old = '''                    state_revision = latest.revision
                    step_record["status"] = "completed"
                    completed.add(step.step_id)'''
        new = '''                    state_revision = latest.revision

                    if (
                        restored_handoff is not None
                        and restored_handoff.step_id == step.step_id
                    ):
                        self.handoff_store.complete(
                            task_id=restored_handoff.task_id,
                            step_id=restored_handoff.step_id,
                            plan_revision=restored_handoff.plan_revision,
                            expected_revision=handoff_revision,
                            claim_id=restored_handoff.claim_id,
                            fencing_token=restored_handoff.fencing_token,
                        )
                        restored_handoff = None

                    step_record["status"] = "completed"
                    completed.add(step.step_id)'''
        controller = once(
            controller, old, new, "post-TaskState handoff completion"
        )

        # Reuse the same restore-session contract as the accepted C2 test.
        regression = r'''

def _install_c3_restorable_session(instance):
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
    instance._create_escalation_session = lambda: session
    return session


def test_c3_resume_renews_long_running_handoff_and_completes_it(tmp_path):
    from rigby2d_agent.model_escalation import ModelEscalationRequest
    from rigby2d_agent.model_escalation_handoff import ModelEscalationHandoffStore

    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)

    handoffs = ModelEscalationHandoffStore(
        tmp_path / "handoffs", lease_seconds=5
    )
    request = ModelEscalationRequest(
        reason="Local execution requires cloud continuation.",
        unresolved_problem="The resumed operation is still running.",
        attempted_approaches=("Local inspection was attempted.",),
        remaining_objective="Complete the second step.",
        context_summary="The first step is already complete.",
    )
    handoffs.create(
        task_id=task_id,
        step_id="second",
        plan_revision=plan.revision,
        source_task_revision=state.revision,
        request=request,
        phase="execution",
    )

    class BlockingLoop:
        def __init__(self, options):
            self.options = options

        async def run(self, task, system_prompt):
            callback = self.options["event_callback"]
            marker = object()
            await callback("started", marker)
            await asyncio.sleep(2.0)
            await callback("succeeded", marker)
            return FakeResult()

    instance, _ = controller(
        factory=lambda **options: BlockingLoop(options),
        task_state_store=store,
        handoff_store=handoffs,
    )
    session = _install_c3_restorable_session(instance)

    report = run(instance.resume(task_id))
    persisted = handoffs.load(
        task_id=task_id, step_id="second", plan_revision=plan.revision
    )

    assert report.status == "needs_review"
    assert session.escalated is True
    assert persisted.status == "completed"
    assert persisted.revision >= 3
    assert persisted.fencing_token == 1


def test_c3_lease_renewal_failure_cancels_and_preserves_claim(
    tmp_path, monkeypatch
):
    from rigby2d_agent.model_escalation import ModelEscalationRequest
    from rigby2d_agent.model_escalation_handoff import ModelEscalationHandoffStore

    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)

    handoffs = ModelEscalationHandoffStore(
        tmp_path / "handoffs", lease_seconds=5
    )
    request = ModelEscalationRequest(
        reason="Local execution requires cloud continuation.",
        unresolved_problem="Lease renewal must remain active.",
        attempted_approaches=("Local execution was attempted.",),
        remaining_objective="Complete the second step.",
        context_summary="The first step is already complete.",
    )
    handoffs.create(
        task_id=task_id,
        step_id="second",
        plan_revision=plan.revision,
        source_task_revision=state.revision,
        request=request,
        phase="execution",
    )

    cancelled = []

    def fail_renewal(**kwargs):
        raise OSError("injected lease renewal failure")

    monkeypatch.setattr(handoffs, "renew_claim", fail_renewal)

    class BlockingLoop:
        def __init__(self, options):
            self.options = options

        async def run(self, task, system_prompt):
            await self.options["event_callback"]("started", object())
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)

    instance, _ = controller(
        factory=lambda **options: BlockingLoop(options),
        task_state_store=store,
        handoff_store=handoffs,
    )
    _install_c3_restorable_session(instance)

    report = run(instance.resume(task_id))
    persisted = handoffs.load(
        task_id=task_id, step_id="second", plan_revision=plan.revision
    )

    assert report.status == "blocked"
    assert persisted.status == "claimed"
    assert cancelled
'''
        if "test_c3_resume_renews_long_running_handoff_and_completes_it" in tests:
            raise RuntimeError("C3 regression tests already exist; refusing duplicate insertion.")
        tests = tests.rstrip() + regression.rstrip() + "\n"

        ast.parse(controller)
        ast.parse(tests)

        cp.write_text(controller, encoding="utf-8", newline="")
        changed.append(cp)
        tp.write_text(tests, encoding="utf-8", newline="")
        changed.append(tp)

        say("PATCH_APPLIED")
        for path in changed:
            say(f"{path.relative_to(PROJECT)} SHA256={sha(path)}")

        code, out = run([
            sys.executable, "-m", "compileall", "-q",
            "src/rigby2d_agent/execution_controller.py",
            "tests/test_execution_controller.py",
        ])
        say(f"COMPILEALL_EXIT={code}")
        say(out)
        if code:
            raise RuntimeError("compileall failed")

        code, out = run([
            sys.executable, "-m", "pytest", "-q",
            "tests/test_execution_controller.py",
        ])
        say(f"TARGETED_EXIT={code}")
        say(out)
        if code:
            raise RuntimeError("Targeted tests failed; full suite not started")

        code, out = run([sys.executable, "-m", "pytest", "-q"])
        say(f"FULL_SUITE_EXIT={code}")
        say(out)
        if code:
            raise RuntimeError("Full test suite failed")

        code, out = run(["git", "diff", "--check"])
        say(f"GIT_DIFF_CHECK_EXIT={code}")
        say(out)
        if code:
            raise RuntimeError("git diff --check failed")

        say("FINAL_HASHES")
        for name, path in paths.items():
            say(f"{name}: {sha(path)}")
        say("PATCH_RESULT=PASS")
        say("AUTO_ROLLBACK=NO")
        return 0

    except Exception as exc:
        say(f"ERROR: {type(exc).__name__}: {exc}")
        say(traceback.format_exc())
        rollback_ok = True

        for path in reversed(changed):
            backup = backups.get(path)
            try:
                if backup is None or not backup.exists():
                    rollback_ok = False
                    say(f"ROLLBACK_BACKUP_MISSING={path}")
                else:
                    shutil.copy2(backup, path)
                    say(f"ROLLBACK_RESTORED={path}")
            except Exception as rollback_exc:
                rollback_ok = False
                say(f"ROLLBACK_ERROR={path}: {rollback_exc}")

        for name, expected in FILES.items():
            path = PROJECT / name
            actual = sha(path) if path.exists() else "MISSING"
            say(f"POST_ROLLBACK {name}: {actual}")
            if actual != expected:
                rollback_ok = False

        say(f"AUTO_ROLLBACK={'PASS' if rollback_ok else 'FAILED'}")
        say("PATCH_RESULT=FAIL")
        return 1

    finally:
        REPORT.write_text("\n".join(log) + "\n", encoding="utf-8")
        print(f"REPORT: {REPORT}")

if __name__ == "__main__":
    raise SystemExit(main())



