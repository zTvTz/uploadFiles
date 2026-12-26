from pathlib import Path
import hashlib
import shutil
import subprocess
import sys
import ast
import traceback

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(r"D:\杂物\uploadFiles")

FILES = {
    "src/rigby2d_agent/execution_controller.py":
        "7111c5d04a4e010bc8507c9cab4e0eaff2e455c8addce82defa7a9f8bc25beae",
    "src/rigby2d_agent/tool_execution_loop.py":
        "78d9f5bf1a4edeac8c9cc364ab674c12f769e085358c9d428ccbb46c58de20e9",
    "src/rigby2d_agent/model_escalation_session.py":
        "5eadbf9040524f6d12855845c34a504f950daee1706c2e0e6b3d39ccdfa72530",
}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one match, got {count}")
    return text.replace(old, new, 1)

def main():
    report = []
    paths = {rel: ROOT / rel for rel in FILES}
    backups = {}
    originals = {}

    for rel, path in paths.items():
        if not path.is_file():
            raise RuntimeError(f"Missing source: {rel}")
        actual = digest(path)
        expected = FILES[rel]
        report.append(f"BASELINE {rel} {actual}")
        if actual != expected:
            raise RuntimeError(
                f"Baseline mismatch: {rel}; expected {expected}, got {actual}"
            )
        originals[rel] = path.read_bytes()

    backup_dir = ROOT / "backups" / f"v33c1-{OUT.name}-{__import__('datetime').datetime.now().strftime('%Y%m%d-%H%M%S')}"
    backup_dir.mkdir(parents=True, exist_ok=False)

    for rel, raw in originals.items():
        target = backup_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        backups[rel] = target

    report.append(f"BACKUP {backup_dir}")

    try:
        # ModelEscalationSession: persistence callback runs only after
        # eligibility checks and before the irreversible in-memory accept.
        rel = "src/rigby2d_agent/model_escalation_session.py"
        text = originals[rel].decode("utf-8")

        text = replace_once(
            text,
            "        request_id: str | None = None,\n    ) -> bool:\n",
            "        request_id: str | None = None,\n"
            "        before_accept: Callable[[ModelEscalationRequest, str], None] | None = None,\n"
            "    ) -> bool:\n",
            "session signature",
        )

        text = replace_once(
            text,
            '        event_id = request_id if request_id is not None else uuid.uuid4().hex\n',
            '        if before_accept is not None and not callable(before_accept):\n'
            '            raise TypeError("before_accept must be callable or None.")\n'
            '        if before_accept is not None and (\n'
            '            inspect.iscoroutinefunction(before_accept)\n'
            '            or inspect.iscoroutinefunction(getattr(before_accept, "__call__", None))\n'
            '        ):\n'
            '            raise TypeError("before_accept must be synchronous.")\n'
            '        event_id = request_id if request_id is not None else uuid.uuid4().hex\n',
            "session callback validation",
        )

        text = replace_once(
            text,
            "            accepted = rejection_code is None\n"
            "            if accepted:\n"
            "                self._escalated = True\n",
            "            accepted = rejection_code is None\n"
            "            if accepted:\n"
            "                if before_accept is not None:\n"
            "                    before_accept(request, phase)\n"
            "                self._escalated = True\n",
            "session persistence-before-acceptance",
        )

        ast.parse(text)
        paths[rel].write_text(text, encoding="utf-8", newline="\n")

        # ToolExecutionLoop: optional callback preserves compatibility with
        # callers and fake sessions that do not use durable handoffs.
        rel = "src/rigby2d_agent/tool_execution_loop.py"
        text = originals[rel].decode("utf-8")

        text = replace_once(
            text,
            "        escalation_session: ModelEscalationSession | None = None,\n"
            "        task_id: str | None = None,\n",
            "        escalation_session: ModelEscalationSession | None = None,\n"
            "        task_id: str | None = None,\n"
            "        escalation_before_accept: Callable[[ModelEscalationRequest, str], None] | None = None,\n",
            "loop signature",
        )

        text = replace_once(
            text,
            "        self.escalation_session = escalation_session\n"
            "        self.task_id = task_id\n",
            "        if escalation_before_accept is not None and not callable(escalation_before_accept):\n"
            '            raise TypeError("escalation_before_accept must be callable or None.")\n'
            "        self.escalation_session = escalation_session\n"
            "        self.task_id = task_id\n"
            "        self.escalation_before_accept = escalation_before_accept\n",
            "loop callback storage",
        )

        text = replace_once(
            text,
            "                    accepted = self.escalation_session.request_escalation(\n"
            "                        escalation_request,\n"
            "                        phase='execution',\n"
            "                        task_id=self.task_id,\n"
            "                    )\n",
            "                    escalation_options = {\n"
            "                        'phase': 'execution',\n"
            "                        'task_id': self.task_id,\n"
            "                    }\n"
            "                    if self.escalation_before_accept is not None:\n"
            "                        escalation_options['before_accept'] = self.escalation_before_accept\n"
            "                    accepted = self.escalation_session.request_escalation(\n"
            "                        escalation_request,\n"
            "                        **escalation_options,\n"
            "                    )\n",
            "loop escalation callback",
        )

        ast.parse(text)
        paths[rel].write_text(text, encoding="utf-8", newline="\n")

        # Controller: accept a handoff store only alongside TaskStateStore.
        rel = "src/rigby2d_agent/execution_controller.py"
        text = originals[rel].decode("utf-8")

        text = replace_once(
            text,
            "        task_state_store: TaskStateStore | None = None,\n"
            "    ):\n",
            "        task_state_store: TaskStateStore | None = None,\n"
            "        handoff_store: Any = None,\n"
            "    ):\n",
            "controller signature",
        )

        text = replace_once(
            text,
            "        self.task_state_store = task_state_store\n",
            "        self.task_state_store = task_state_store\n"
            "        if handoff_store is not None:\n"
            "            if task_state_store is None:\n"
            "                raise ExecutionControllerError(\n"
            '                    "handoff_store requires task_state_store."\n'
            "                )\n"
            "            if not callable(getattr(handoff_store, 'create', None)):\n"
            "                raise ExecutionControllerError(\n"
            "                    'handoff_store.create is required.'\n"
            "                )\n"
            "        self.handoff_store = handoff_store\n",
            "controller store configuration",
        )

        text = replace_once(
            text,
            "        task_id=None,\n"
            "    ):\n"
            "        options = {\n",
            "        task_id=None,\n"
            "        escalation_before_accept=None,\n"
            "    ):\n"
            "        options = {\n",
            "controller loop signature",
        )

        text = replace_once(
            text,
            '        if escalation_session is not None:\n'
            '            options["escalation_session"] = escalation_session\n'
            '            options["task_id"] = task_id\n'
            "        return self.execution_loop_factory(**options)\n",
            '        if escalation_session is not None:\n'
            '            options["escalation_session"] = escalation_session\n'
            '            options["task_id"] = task_id\n'
            '        if escalation_before_accept is not None:\n'
            '            options["escalation_before_accept"] = escalation_before_accept\n'
            "        return self.execution_loop_factory(**options)\n",
            "controller loop callback forwarding",
        )

        # Add callback immediately before the normal execution loop is built.
        anchor = (
            "                    loop = self._make_loop(\n"
            "                        retrieval,\n"
            "                        event_callback=event_callback,\n"
        )
        callback_code = (
            "                    escalation_before_accept = None\n"
            "                    if self.handoff_store is not None:\n"
            "                        if not persisted:\n"
            "                            raise ExecutionControllerError(\n"
            "                                'Durable escalation handoff requires persisted task state.'\n"
            "                            )\n"
            "                        def escalation_before_accept(request, phase):\n"
            "                            self.handoff_store.create(\n"
            "                                task_id=task_id,\n"
            "                                step_id=step.step_id,\n"
            "                                plan_revision=plan.revision,\n"
            "                                source_task_revision=state_revision,\n"
            "                                request=request,\n"
            "                                phase=phase,\n"
            "                            )\n"
        )
        text = replace_once(
            text,
            anchor,
            callback_code + anchor,
            "normal run callback creation",
        )

        # Only the normal run path gets a create callback in C1.
        call_anchor = (
            "                     loop = self._make_loop(\n"
            "                         retrieval,\n"
            "                         event_callback=event_callback,\n"
            "                                escalation_session=escalation_session,\n"
            "                                task_id=task_id,\n"
            "                     )\n"
        )
        call_new = (
            "                     loop = self._make_loop(\n"
            "                         retrieval,\n"
            "                         event_callback=event_callback,\n"
            "                                escalation_session=escalation_session,\n"
            "                                task_id=task_id,\n"
            "                                escalation_before_accept=escalation_before_accept,\n"
            "                     )\n"
        )
        text = replace_once(text, call_anchor, call_new, "normal run callback forwarding")

        ast.parse(text)
        paths[rel].write_text(text, encoding="utf-8", newline="\n")

        # Confirm all edited sources parse and are changed from their baselines.
        for rel, path in paths.items():
            ast.parse(path.read_text(encoding="utf-8"))
            current = digest(path)
            if current == FILES[rel]:
                raise RuntimeError(f"Expected source change missing: {rel}")
            report.append(f"UPDATED {rel} {current}")

        # Targeted and full test gates.
        commands = [
            [sys.executable, "-m", "pytest", "-q",
             "tests/test_tool_execution_escalation.py",
             "tests/test_execution_controller_escalation_session.py"],
            [sys.executable, "-m", "pytest", "-q"],
        ]

        for command in commands:
            report.append("RUN " + " ".join(command))
            result = subprocess.run(
                command, cwd=str(ROOT), text=True,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT
            )
            report.append(result.stdout)
            report.append(f"EXIT={result.returncode}")
            if result.returncode != 0:
                raise RuntimeError("Test gate failed.")

        # Git whitespace validation; warnings are retained for review.
        result = subprocess.run(
            ["git", "diff", "--check"],
            cwd=str(ROOT), text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
        report.append("GIT DIFF CHECK\n" + result.stdout)
        report.append(f"GIT_DIFF_CHECK_EXIT={result.returncode}")
        if result.returncode != 0:
            raise RuntimeError("git diff --check failed.")

        report.append("PATCH_RESULT=PASS")
        return report

    except Exception:
        report.append("PATCH_RESULT=FAIL; ROLLBACK STARTED")
        report.append(traceback.format_exc())
        for rel, raw in originals.items():
            paths[rel].write_bytes(raw)
            if digest(paths[rel]) != FILES[rel]:
                report.append(f"ROLLBACK_HASH_FAILURE {rel}")
                raise RuntimeError(f"Rollback verification failed: {rel}")
        report.append("ROLLBACK=VERIFIED")
        print("\n".join(report))
        raise

if __name__ == "__main__":
    try:
        lines = main()
        print("\n".join(lines))
    except Exception as exc:
        print(f"FATAL: {type(exc).__name__}: {exc}")
        sys.exit(1)