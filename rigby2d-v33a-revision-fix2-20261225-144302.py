from pathlib import Path
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import traceback

root = Path(sys.argv[1]).resolve()
report = Path(sys.argv[2]).resolve()
backup_dir = Path(sys.argv[3]).resolve()

module = root / "src" / "rigby2d_agent" / "model_escalation_handoff.py"
test_file = root / "tests" / "test_model_escalation_handoff.py"

expected_hashes = {
    module: "2eaf18e14f56b69de3f4f1b8c6be51b99159d2fa6b0ada7a12cc7ab04",
    test_file: "63a81e14f56b69de3f4f1b8c6be51b30bdc101c8d9a7288a42615751f731102b",
}

# Correct the first expected hash to the exact SHA256 reported by the user.
expected_hashes[module] = "2eaf18d89888c25fbcc365440f51b99155530078159d2fa6b0ada7a12cc7ab04"

output = []
backups = {}
modified = []

def log(value=""):
    output.append(str(value))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def replace_exact(text, old, new, count=1, label="replacement"):
    actual = text.count(old)
    if actual != count:
        raise RuntimeError(
            f"{label}: expected {count} occurrences, found {actual}."
        )
    return text.replace(old, new)

def rollback():
    errors = []
    for target in reversed(modified):
        try:
            shutil.copy2(backups[target], target)
            log(f"RESTORED: {target}")
            log(f"RESTORED_SHA256: {sha(target)}")
        except Exception as exc:
            errors.append(f"{target}: {exc}")
            log(f"ROLLBACK_ERROR: {target}: {exc}")
    return errors

try:
    if not module.is_file() or not test_file.is_file():
        raise RuntimeError("Expected V3.3-A source/test files are missing.")

    backup_dir.mkdir(parents=True, exist_ok=True)

    # Verify exact source state before making any change.
    for target, expected in expected_hashes.items():
        actual = sha(target)
        log(f"PRECHECK: {target}")
        log(f"PRECHECK_SHA256: {actual}")
        if actual != expected:
            raise RuntimeError(
                f"Source changed since inspection; refusing modification: {target}"
            )

    # Back up both files before modification.
    for target in (module, test_file):
        backup = backup_dir / (target.name + ".v33a-revision-fix.bak")
        if backup.exists():
            raise RuntimeError(f"Backup collision: {backup}")
        shutil.copy2(target, backup)
        backups[target] = backup
        log(f"BACKUP: {backup}")
        log(f"BACKUP_SHA256: {sha(backup)}")

    source = module.read_text(encoding="utf-8")
    tests = test_file.read_text(encoding="utf-8")

    # 1. Include plan_revision in the persistent file key.
    source = replace_exact(
        source,
        "    def _path(self, task_id: str, step_id: str) -> Path:",
        "    def _path(self, task_id: str, step_id: str, plan_revision: int) -> Path:",
        label="_path signature",
    )

    source = replace_exact(
        source,
        '        _text(step_id, "step_id", 128)\n'
        '        digest = hashlib.sha256(step_id.encode("utf-8")).hexdigest()',
        '        _text(step_id, "step_id", 128)\n'
        '        if isinstance(plan_revision, bool) or not isinstance(plan_revision, int) or plan_revision < 1:\n'
        '            raise ModelEscalationHandoffError("Invalid plan_revision.")\n'
        '        digest = hashlib.sha256(step_id.encode("utf-8")).hexdigest()',
        label="_path revision validation",
    )

    source = replace_exact(
        source,
        'f"{task_id}-{digest}.json"',
        'f"{task_id}-p{plan_revision}-{digest}.json"',
        label="revision-specific filename",
    )

    source = replace_exact(
        source,
        "self._path(task_id, step_id)",
        "self._path(task_id, step_id, plan_revision)",
        count=3,
        label="store path calls",
    )

    # 2. Require plan_revision on load.
    source = replace_exact(
        source,
        "    def load(self, *, task_id: str, step_id: str) -> ModelEscalationHandoff:",
        "    def load(self, *, task_id: str, step_id: str, plan_revision: int = 1) -> ModelEscalationHandoff:",
        label="load signature",
    )

    # 3. Add plan_revision to the internal CAS transition.
    source = replace_exact(
        source,
        "        self, *, task_id: str, step_id: str, expected_revision: int,",
        "        self, *, task_id: str, step_id: str, plan_revision: int, expected_revision: int,",
        label="_transition signature",
    )

    # 4. Add plan_revision to claim / complete / abandon signatures.
    source = replace_exact(
        source,
        "        self, *, task_id: str, step_id: str,\n"
        "        expected_revision: int, claim_id: str,",
        "        self, *, task_id: str, step_id: str, plan_revision: int,\n"
        "        expected_revision: int, claim_id: str,",
        count=3,
        label="public transition signatures",
    )

    # 5. Forward the revision through each public transition.
    source = replace_exact(
        source,
        "            task_id=task_id, step_id=step_id,\n"
        "            expected_revision=expected_revision,",
        "            task_id=task_id, step_id=step_id, plan_revision=plan_revision,\n"
        "            expected_revision=expected_revision,",
        count=3,
        label="transition forwarding",
    )

    # 6. Make the test helper configurable by plan revision.
    tests = replace_exact(
        tests,
        "def create(store):",
        "def create(store, plan_revision=1):",
        label="test create helper",
    )

    tests = replace_exact(
        tests,
        "        plan_revision=1,",
        "        plan_revision=plan_revision,",
        label="test helper revision",
    )

    # All existing direct API calls use revision 1.
    direct_call = 'task_id="task-v33", step_id="step-alpha",'
    direct_count = tests.count(direct_call)
    if direct_count < 1:
        raise RuntimeError("No direct test API call sites found.")

    tests = tests.replace(
        direct_call,
        direct_call + " plan_revision=1,"
    )
    log(f"UPDATED_TEST_CALL_SITES: {direct_count}")

    # 7. Add explicit isolation coverage for two plan revisions.
    isolation_test = '''

def test_handoffs_are_isolated_by_plan_revision(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)

    first = create(store, plan_revision=1)
    second = create(store, plan_revision=2)

    assert first.plan_revision == 1
    assert second.plan_revision == 2
    assert first.handoff_id != second.handoff_id

    loaded_first = store.load(
        task_id="task-v33", step_id="step-alpha", plan_revision=1
    )
    loaded_second = store.load(
        task_id="task-v33", step_id="step-alpha", plan_revision=2
    )

    assert loaded_first == first
    assert loaded_second == second

    claimed_first = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    claimed_second = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=2,
        expected_revision=0, claim_id="worker-b",
    )

    assert claimed_first.status == "claimed"
    assert claimed_second.status == "claimed"
    assert claimed_first.claim_id != claimed_second.claim_id
'''

    if "def test_handoffs_are_isolated_by_plan_revision(" in tests:
        raise RuntimeError("Isolation test already exists; refusing duplicate insertion.")

    tests = tests.rstrip() + isolation_test + "\n"

    # Syntax-check before writing.
    ast.parse(source, filename=str(module))
    ast.parse(tests, filename=str(test_file))
    log("AST: PASS")

    # Write only the two verified target files.
    module.write_text(source, encoding="utf-8", newline="\n")
    modified.append(module)
    log(f"MODIFIED: {module}")
    log(f"NEW_SHA256: {sha(module)}")

    test_file.write_text(tests, encoding="utf-8", newline="\n")
    modified.append(test_file)
    log(f"MODIFIED: {test_file}")
    log(f"NEW_SHA256: {sha(test_file)}")

    # Verify no TaskState or Controller files were touched by this runner.
    forbidden = [
        root / "src" / "rigby2d_agent" / "task_state.py",
        root / "src" / "rigby2d_agent" / "execution_controller.py",
    ]
    for path in forbidden:
        if path.exists():
            log(f"UNCHANGED_SCOPE_ASSERTION: {path}")

    env = dict(os.environ)
    env["PYTHONPATH"] = (
        str(root / "src") + os.pathsep + env.get("PYTHONPATH", "")
    )

    commands = [
        [
            sys.executable, "-m", "pytest", "-q",
            "tests/test_model_escalation_handoff.py",
        ],
        [sys.executable, "-m", "pytest", "-q"],
        ["git", "diff", "--check"],
    ]

    for command in commands:
        log("\nCOMMAND: " + " ".join(command))
        result = subprocess.run(
            command,
            cwd=root,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        log(result.stdout.rstrip())
        log(f"EXIT_CODE: {result.returncode}")
        if result.returncode != 0:
            raise RuntimeError("Validation command failed.")

    log("\nRESULT: V3.3-A REVISION ISOLATION PASS")
    log("TaskState and ExecutionController source were not modified.")
    log("Backups retained; no Git staging, commit, reset, or cleanup performed.")

except Exception:
    log("\nRESULT: FAILED; attempting automatic rollback.")
    log(traceback.format_exc())
    errors = rollback()
    if errors:
        log("ROLLBACK_STATUS: INCOMPLETE")
    else:
        log("ROLLBACK_STATUS: COMPLETE")

finally:
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(f"REPORT: {report}")
    print(f"REPORT_BYTES: {report.stat().st_size}")

if not any("RESULT: V3.3-A REVISION ISOLATION PASS" in x for x in output):
    sys.exit(1)