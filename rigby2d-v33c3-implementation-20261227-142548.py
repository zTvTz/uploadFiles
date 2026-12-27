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

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUTPUT_DIR = Path(r"D:\杂物\uploadFiles")
STAMP = os.environ.get("RIGBY_V33C3_STAMP", "unknown")
REPORT = OUTPUT_DIR / f"rigby2d-v33c3-implementation-{STAMP}.txt"

FILES = {
    "src/rigby2d_agent/execution_controller.py":
        "301a473d58e71912d22781a5780b1a6cd86353ae85bbf02f0395cf84a7e8eee9",
    "tests/test_execution_controller.py":
        "d0b10f73308d1fd23f963d0bf67a17276648aa95cd09f94b1df2cc2b047b42f5",
}

def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run_command(args, cwd):
    result = subprocess.run(
        args, cwd=str(cwd), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8", errors="replace",
    )
    return result.returncode, result.stdout

def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one match, found {count}"
        )
    return source.replace(old, new, 1)

def write_text(path: Path, content: str):
    path.write_text(content, encoding="utf-8", newline="")

def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    lines = []
    backups = {}
    changed = []

    def log(value=""):
        lines.append(str(value))

    try:
        log("V3.3-C3 IMPLEMENTATION")
        log(f"Time: {datetime.now().isoformat(timespec='seconds')}")
        log(f"Project: {PROJECT}")
        log("PowerShell 5.1 launcher / Python patch runner")
        log("")

        if not PROJECT.is_dir():
            raise RuntimeError(f"Project not found: {PROJECT}")

        paths = {name: PROJECT / name for name in FILES}
        for name, path in paths.items():
            if not path.is_file():
                raise RuntimeError(f"Required file missing: {name}")
            actual = sha(path)
            expected = FILES[name]
            log(f"BASELINE {name}")
            log(f"  expected: {expected}")
            log(f"  actual:   {actual}")
            if actual != expected:
                raise RuntimeError(
                    f"Baseline hash mismatch; no files modified: {name}"
                )

        backup_dir = PROJECT / "backups" / f"v33c3-implementation-{STAMP}"
        if backup_dir.exists():
            raise RuntimeError(f"Backup directory already exists: {backup_dir}")
        backup_dir.mkdir(parents=True)

        for name, path in paths.items():
            backup = backup_dir / Path(name).name
            shutil.copy2(path, backup)
            backups[path] = backup

        log("")
        log(f"BACKUP: {backup_dir}")

        controller_path = paths["src/rigby2d_agent/execution_controller.py"]
        test_path = paths["tests/test_execution_controller.py"]

        controller = controller_path.read_text(encoding="utf-8")
        tests = test_path.read_text(encoding="utf-8")

        # Constructor must require the complete lease lifecycle API.
        old = '''            for method_name in (
                "load_if_exists",
                "claim",
                "reclaim_expired",
            ):'''
        new = '''            for method_name in (
                "load_if_exists",
                "claim",
                "reclaim_expired",
                "renew_claim",
                "complete",
            ):'''
        controller = replace_once(
            controller, old, new, "handoff store API validation"
        )

        # Insert an execution wrapper that renews the lease independently
        # of tool events. It cancels the active execution if fencing/renewal
        # fails, and leaves the durable claim to expire naturally.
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
        """Run a resumed step while renewing its fenced handoff lease."""
        if self.handoff_store is None:
            raise ExecutionControllerError(
                "Handoff lease renewal requires a configured handoff store."
            )

        lease_seconds = getattr(self.handoff_store, "lease_seconds", None)
        if (
            isinstance(lease_seconds, bool)
            or not isinstance(lease_seconds, (int, float))
            or lease_seconds <= 0
        ):
            raise ExecutionControllerError(
                "Handoff store exposes an invalid lease duration."
            )

        revision = handoff.revision
        interval = max(0.25, float(lease_seconds) / 3.0)
        execution = asyncio.create_task(
            loop.run(task=task, system_prompt=system_prompt)
        )

        try:
            while True:
                done, _ = await asyncio.wait(
                    {execution},
                    timeout=interval,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if done:
                    return execution.result(), revision

                try:
                    renewed = self.handoff_store.renew_claim(
                        task_id=handoff.task_id,
                        step_id=handoff.step_id,
                        plan_revision=handoff.plan_revision,
                        expected_revision=revision,
                        claim_id=handoff.claim_id,
                        fencing_token=handoff.fencing_token,
                    )
                except Exception as exc:
                    execution.cancel()
                    await asyncio.gather(
                        execution, return_exceptions=True
                    )
                    raise ExecutionControllerError(
                        "Persisted handoff lease renewal failed; "
                        "the resumed execution was cancelled."
                    ) from exc

                revision = renewed.revision
        finally:
            # Outer cancellation must not leave an untracked execution task.
            if not execution.done():
                execution.cancel()
                await asyncio.gather(
                    execution, return_exceptions=True
                )

'''
        controller = replace_once(
            controller, anchor, method + anchor,
            "lease runner insertion point"
        )

        # Replace only the first matching loop.run call: this is the resume
        # path. The normal first-run path remains unchanged.
        run_anchor = '''                result = await loop.run(
                    task=step.objective,
                    system_prompt=system_prompt,
                )'''
        run_replacement = '''                handoff_revision = None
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
        controller = replace_once(
            controller, run_anchor, run_replacement,
            "resume execution call replacement"
        )

        # Terminalize only after TaskState has durably recorded step success.
        completion_anchor = '''                    state_revision = latest.revision
                    step_record["status"] = "completed"
                    completed.add(step.step_id)'''
        completion_replacement = '''                    state_revision = latest.revision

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
        controller = replace_once(
            controller, completion_anchor, completion_replacement,
            "successful step handoff completion"
        )

        # Regression: a step longer than the renewal interval must retain
        # ownership and complete the handoff with the renewed revision.
        regression = r'''

def test_resume_renews_long_running_handoff_and_completes_it(tmp_path):
    from rigby2d_agent.model_escalation import ModelEscalationRequest
    from rigby2d_agent.model_escalation_handoff import (
        ModelEscalationHandoffStore,
    )

    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)

    handoff_store = ModelEscalationHandoffStore(
        tmp_path / "handoffs", lease_seconds=5
    )
    request = ModelEscalationRequest(
        reason="Local execution requires cloud continuation.",
        unresolved_problem="The resumed step is still running.",
        attempted_approaches=("Local inspection was attempted.",),
        remaining_objective="Complete the second step.",
        context_summary="The first step is already complete.",
    )
    handoff_store.create(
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

    def factory(**options):
        return BlockingLoop(options)

    instance, _ = controller(
        factory=factory,
        task_state_store=store,
        handoff_store=handoff_store,
    )
    report = run(instance.resume(task_id))

    persisted = handoff_store.load_if_exists(
        task_id=task_id,
        step_id="second",
        plan_revision=plan.revision,
    )

    assert report.status == "needs_review"
    assert persisted.status == "completed"
    # pending -> claimed -> at least one renewal -> completed
    assert persisted.revision >= 3
    assert persisted.claim_id is not None
    assert persisted.fencing_token == 1


def test_resume_lease_renewal_failure_cancels_execution_and_keeps_claim(
    tmp_path, monkeypatch
):
    from rigby2d_agent.model_escalation import ModelEscalationRequest
    from rigby2d_agent.model_escalation_handoff import (
        ModelEscalationHandoffStore,
    )

    task, plan, store, task_id, state = _make_interrupted_resume_task(tmp_path)
    state = _authorize_resume(store, task_id, state)

    handoff_store = ModelEscalationHandoffStore(
        tmp_path / "handoffs", lease_seconds=5
    )
    request = ModelEscalationRequest(
        reason="Local execution requires cloud continuation.",
        unresolved_problem="Lease renewal must remain active.",
        attempted_approaches=("Local execution was attempted.",),
        remaining_objective="Complete the second step.",
        context_summary="The first step is already complete.",
    )
    handoff_store.create(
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

    monkeypatch.setattr(
        handoff_store, "renew_claim", fail_renewal
    )

    class BlockingLoop:
        def __init__(self, options):
            self.options = options

        async def run(self, task, system_prompt):
            callback = self.options["event_callback"]
            await callback("started", object())
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(True)

    def factory(**options):
        return BlockingLoop(options)

    instance, _ = controller(
        factory=factory,
        task_state_store=store,
        handoff_store=handoff_store,
    )
    report = run(instance.resume(task_id))

    persisted = handoff_store.load_if_exists(
        task_id=task_id,
        step_id="second",
        plan_revision=plan.revision,
    )

    assert report.status == "blocked"
    assert persisted.status == "claimed"
    assert cancelled
    # No successful completion or abandonment is recorded on lease loss.
'''
        if "test_resume_renews_long_running_handoff_and_completes_it" in tests:
            raise RuntimeError("C3 regression tests already exist; refusing duplicate insertion.")
        tests = tests.rstrip() + regression + "\n"

        # Parse before writing.
        ast.parse(controller)
        ast.parse(tests)

        write_text(controller_path, controller)
        changed.append(controller_path)
        write_text(test_path, tests)
        changed.append(test_path)

        log("")
        log("PATCH: applied")
        for path in changed:
            log(f"  {path.relative_to(PROJECT)}")
            log(f"  SHA256={sha(path)}")

        # Syntax / compile validation.
        code, output = run_command(
            [sys.executable, "-m", "compileall", "-q",
             "src/rigby2d_agent/execution_controller.py",
             "tests/test_execution_controller.py"],
            PROJECT,
        )
        log("")
        log(f"COMPILEALL_EXIT={code}")
        log(output)
        if code != 0:
            raise RuntimeError("compileall failed")

        # Targeted controller tests.
        code, output = run_command(
            [sys.executable, "-m", "pytest", "-q",
             "tests/test_execution_controller.py"],
            PROJECT,
        )
        log("")
        log(f"TARGETED_EXIT={code}")
        log(output)
        if code != 0:
            raise RuntimeError("Targeted execution-controller tests failed")

        # Full test suite.
        code, output = run_command(
            [sys.executable, "-m", "pytest", "-q"],
            PROJECT,
        )
        log("")
        log(f"FULL_SUITE_EXIT={code}")
        log(output)
        if code != 0:
            raise RuntimeError("Full test suite failed")

        # Whitespace validation.
        code, output = run_command(
            ["git", "diff", "--check"],
            PROJECT,
        )
        log("")
        log(f"GIT_DIFF_CHECK_EXIT={code}")
        log(output)
        if code != 0:
            raise RuntimeError("git diff --check failed")

        log("")
        log("FINAL HASHES")
        for name, path in paths.items():
            log(f"{name}: {sha(path)}")

        log("")
        log("PATCH_RESULT=PASS")
        log("AUTO_ROLLBACK=NO")
        return 0

    except Exception as exc:
        log("")
        log(f"ERROR: {type(exc).__name__}: {exc}")
        log(traceback.format_exc())

        rollback_ok = True
        for path in reversed(changed):
            backup = backups.get(path)
            try:
                if backup is not None and backup.exists():
                    shutil.copy2(backup, path)
                    log(f"ROLLBACK RESTORED: {path}")
                else:
                    rollback_ok = False
                    log(f"ROLLBACK BACKUP MISSING: {path}")
            except Exception as rollback_exc:
                rollback_ok = False
                log(f"ROLLBACK ERROR: {path}: {rollback_exc}")

        for name, expected in FILES.items():
            path = PROJECT / name
            if path.exists():
                actual = sha(path)
                log(f"POST-ROLLBACK {name}: {actual}")
                if actual != expected:
                    rollback_ok = False

        log(f"AUTO_ROLLBACK={'PASS' if rollback_ok else 'FAILED'}")
        log("PATCH_RESULT=FAIL")
        return 1

    finally:
        REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

if __name__ == "__main__":
    raise SystemExit(main())
