from pathlib import Path
import ast
import hashlib
import shutil
import subprocess
import sys
import time

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
TEST = PROJECT / "tests" / "test_tool_execution_escalation.py"
PYTHON = PROJECT / ".venv" / "Scripts" / "python.exe"
BACKUP_ROOT = PROJECT / "backups"
EXPECTED_SHA256 = "1c5811f50512c9f98286c336f382ded22dcf75e91a03ad24bd7f8f93db8a44a2"

report = []

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(args):
    report.append("RUN " + " ".join(str(x) for x in args))
    result = subprocess.run(
        args, cwd=PROJECT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    report.append(result.stdout.rstrip())
    report.append(f"EXIT={result.returncode}")
    return result.returncode

if not TEST.is_file() or not PYTHON.is_file():
    raise SystemExit("Required project file or Python executable missing.")

original = TEST.read_bytes()
before = hashlib.sha256(original).hexdigest()
report.append(f"BASELINE {TEST.relative_to(PROJECT)} {before}")

if before != EXPECTED_SHA256:
    raise SystemExit(
        "Baseline hash mismatch. No file changed; current test file must be re-inspected."
    )

text = original.decode("utf-8")

old = (
    "    def request_escalation(self, request, *, phase, task_id=None):\n"
    "        self.escalation_events.append((request, phase, task_id))\n"
    "        if self.accepted:\n"
    "            self.escalated = True\n"
    "        return self.accepted\n"
)
new = (
    "    def request_escalation(\n"
    "        self, request, *, phase, task_id=None, before_accept=None\n"
    "    ):\n"
    "        self.escalation_events.append((request, phase, task_id))\n"
    "        if self.accepted:\n"
    "            if before_accept is not None:\n"
    "                before_accept(request, phase)\n"
    "            self.escalated = True\n"
    "        return self.accepted\n"
)

if text.count(old) != 1:
    raise SystemExit(
        f"FakeSession method anchor count is {text.count(old)}; no file changed."
    )

test_names = (
    "test_escalation_persistence_callback_runs_before_acceptance",
    "test_escalation_persistence_failure_prevents_acceptance",
)
for name in test_names:
    if f"def {name}(" in text:
        raise SystemExit(f"Test already exists: {name}; no file changed.")

text = text.replace(old, new, 1)

addition = '''

@pytest.mark.asyncio
async def test_escalation_persistence_callback_runs_before_acceptance():
    session = FakeSession([
        assistant_tool(escalation_call()),
        assistant_final("Cloud continuation completed."),
    ])
    callback_observations = []

    def persist_before_accept(request, phase):
        callback_observations.append(
            (phase, session.escalated, request.reason)
        )

    loop = ToolExecutionLoop(
        FakeLLM(), FakeMCP(), retrieval(),
        escalation_session=session,
        task_id="task-persist-order",
        escalation_before_accept=persist_before_accept,
    )

    result = await loop.run("Inspect project.", "Expert.")

    assert result.status == "model_completed"
    assert callback_observations == [
        ("execution", False, "reasoning_limit")
    ]
    assert session.escalated is True
    assert len(session.requests) == 2


@pytest.mark.asyncio
async def test_escalation_persistence_failure_prevents_acceptance():
    session = FakeSession([
        assistant_tool(escalation_call()),
        assistant_final("This response must not be requested."),
    ])

    def fail_persistence(request, phase):
        raise OSError("persistence unavailable")

    loop = ToolExecutionLoop(
        FakeLLM(), FakeMCP(), retrieval(),
        escalation_session=session,
        task_id="task-persist-failure",
        escalation_before_accept=fail_persistence,
    )

    with pytest.raises(ToolExecutionError, match="persistence unavailable"):
        await loop.run("Inspect project.", "Expert.")

    assert session.escalated is False
    assert len(session.requests) == 1
    assert len(session.escalation_events) == 1
'''

text += addition
ast.parse(text)

BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
backup_dir = BACKUP_ROOT / f"v33c1-regression-{time.strftime('%Y%m%d-%H%M%S')}"
backup_dir.mkdir()
backup = backup_dir / TEST.name
shutil.copy2(TEST, backup)
report.append(f"BACKUP {backup}")

changed = False
try:
    TEST.write_text(text, encoding="utf-8", newline="\n")
    changed = True

    if digest(TEST) == before:
        raise RuntimeError("Test file hash did not change after patch.")

    ast.parse(TEST.read_text(encoding="utf-8"))
    report.append(f"UPDATED {TEST.relative_to(PROJECT)} {digest(TEST)}")

    targeted = run([
        str(PYTHON), "-m", "pytest", "-q",
        "tests/test_tool_execution_escalation.py",
    ])
    if targeted != 0:
        raise RuntimeError("Targeted regression tests failed.")

    full = run([str(PYTHON), "-m", "pytest", "-q"])
    if full != 0:
        raise RuntimeError("Full test suite failed.")

    diff = subprocess.run(
        ["git", "diff", "--check"],
        cwd=PROJECT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    report.append("GIT DIFF CHECK")
    report.append(diff.stdout.rstrip())
    report.append(f"GIT_DIFF_CHECK_EXIT={diff.returncode}")
    if diff.returncode != 0:
        raise RuntimeError("git diff --check failed.")

    report.append("PATCH_RESULT=PASS")
    report.append(f"FINAL_TEST_SHA256={digest(TEST)}")

except Exception as exc:
    report.append(f"FAILURE={type(exc).__name__}: {exc}")
    if changed:
        shutil.copy2(backup, TEST)
        restored = digest(TEST) == before
        report.append(f"ROLLBACK={'VERIFIED' if restored else 'FAILED'}")
        report.append(f"RESTORED_SHA256={digest(TEST)}")
    report.append("PATCH_RESULT=FAIL")
    print("\n".join(report))
    raise SystemExit(1)

print("\n".join(report))