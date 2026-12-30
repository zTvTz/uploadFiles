import hashlib
import os
import shutil
import subprocess
import sys
import traceback
from pathlib import Path
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(os.environ["RIGBY_V50E_REPORT"])
BACKUP = PROJECT / "backups" / (
    "v50e-acceptance-criteria-" + datetime.now().strftime("%Y%m%d-%H%M%S")
)

EXPECTED = {
    "src/rigby2d_agent/task_verifier.py":
        "0040ef01d957fded2e284a24206e791042c9af489447f8e39a632bc1a28656a8",
    "src/rigby2d_agent/execution_controller.py":
        "388bac932b045504e1774441392cf0342ce1a4b84d458712ba45169f84034c8a",
    "tests/test_task_verifier.py":
        "a318533054ba789febf66f2439ff702e7ef27329d5b2aa0eee673abe9263dfa4",
    "tests/test_execution_controller.py":
        "43d5bd0b5c2f20ead06a8974b3f9d17626ccbde777d5e0bc8b07ff5d96c36645",
}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read_text(path):
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    newline = "\r\n" if b"\r\n" in raw else "\n"
    return text.replace("\r\n", "\n"), newline, bom

def write_text(path, text, newline, bom):
    data = text.replace("\n", newline).encode("utf-8")
    if bom:
        data = b"\xef\xbb\xbf" + data
    path.write_bytes(data)

def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one match, found {count}"
        )
    return text.replace(old, new, 1)

def run_command(args, label):
    p = subprocess.run(
        args,
        cwd=str(PROJECT),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    report.append(f"\n===== {label} (exit={p.returncode}) =====\n")
    report.append(p.stdout or "(no output)\n")
    if p.returncode != 0:
        raise RuntimeError(f"{label} failed with exit code {p.returncode}")

report = []
backed_up = False

try:
    report.append("RIGBY2D V5.0-E ACCEPTANCE CRITERIA PATCH\n")
    report.append(f"Project: {PROJECT}\n")
    report.append(f"Backup: {BACKUP}\n")

    if not PROJECT.is_dir():
        raise RuntimeError("Project directory does not exist.")

    # Preflight all four files before any write.
    paths = {}
    for rel, expected in EXPECTED.items():
        path = PROJECT / rel
        if not path.is_file():
            raise RuntimeError(f"Missing source file: {rel}")
        actual = sha(path)
        report.append(f"BASELINE {rel}: {actual}\n")
        if actual != expected:
            raise RuntimeError(
                f"Baseline SHA256 mismatch for {rel}; refusing to patch."
            )
        paths[rel] = path

    # Read and prepare every patch in memory before making any changes.
    contents = {}
    formats = {}
    for rel, path in paths.items():
        contents[rel], newline, bom = read_text(path)
        formats[rel] = (newline, bom)

    verifier = "src/rigby2d_agent/task_verifier.py"
    text = contents[verifier]

    old = '''        acceptance_criteria: Mapping[str, Any] | None = None,
        animation_name: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task must be a non-empty string.")

        if acceptance_criteria is not None and not isinstance(
            acceptance_criteria, Mapping
        ):
            raise TypeError("acceptance_criteria must be a mapping.")

        result = self._make_result()
'''
    new = '''        acceptance_criteria: tuple[str, ...] | list[str] | None = None,
        animation_name: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task must be a non-empty string.")

        if acceptance_criteria is None:
            criteria = ()
        elif isinstance(acceptance_criteria, (tuple, list)):
            if any(
                not isinstance(item, str) or not item.strip()
                for item in acceptance_criteria
            ):
                raise ValueError(
                    "acceptance_criteria must contain non-empty strings."
                )
            criteria = tuple(acceptance_criteria)
        else:
            raise TypeError(
                "acceptance_criteria must be a tuple or list of strings."
            )

        result = self._make_result()
        result["criteria_results"] = [
            {
                "criterion": criterion,
                "status": "needs_review",
                "evidence": [],
                "reason": (
                    "No deterministic evaluator has confirmed this criterion."
                ),
            }
            for criterion in criteria
        ]
        result["acceptance_status"] = (
            "needs_review" if criteria else "not_requested"
        )
'''
    text = replace_once(text, old, new, "TaskVerifier input contract")

    old = '''        if validation_explicitly_failed:
            result["status"] = "failed"
        elif (
            passed_validation
            and has_inspection
            and required_evidence_complete
            and not result["failed"]
        ):
            result["status"] = "passed"
        else:
            result["status"] = "needs_review"

        return result
'''
    new = '''        else:
            result["status"] = "needs_review"

        # Retrieved tool payloads are evidence, not proof that a natural-
        # language acceptance condition has been satisfied.
        if criteria:
            result["acceptance_status"] = "needs_review"
            if result["status"] != "failed":
                result["status"] = "needs_review"
            result["warnings"].append(
                "Acceptance criteria remain unverified: no deterministic "
                "evaluator has confirmed each criterion."
            )

        return result
'''
    new = '''        if validation_explicitly_failed:
            result["status"] = "failed"
        elif (
            passed_validation
            and has_inspection
            and required_evidence_complete
            and not result["failed"]
        ):
            result["status"] = "passed"
        else:
            result["status"] = "needs_review"

        # Retrieved tool payloads are evidence, not proof that a natural-
        # language acceptance condition has been satisfied.
        if criteria:
            result["acceptance_status"] = "needs_review"
            if result["status"] != "failed":
                result["status"] = "needs_review"
            result["warnings"].append(
                "Acceptance criteria remain unverified: no deterministic "
                "evaluator has confirmed each criterion."
            )

        return result
'''
    start = text.rfind("        if validation_explicitly_failed:")
    end_marker = "        return result\n"
    end = text.find(end_marker, start)

    if start < 0 or end < 0:
        raise RuntimeError(
            "Could not locate the TaskVerifier final status block."
        )

    if text.find(
        "        if validation_explicitly_failed:",
        start + 1
    ) >= 0:
        raise RuntimeError(
            "TaskVerifier final status anchor is not unique."
        )

    end += len(end_marker)
    text = text[:start] + new + text[end:]
    contents[verifier] = text

    controller = "src/rigby2d_agent/execution_controller.py"
    text = contents[controller]

    old = '''                    project_path,
                    animation_name=animation_name,
                )
'''
    new = '''                    project_path,
                    acceptance_criteria=definition.acceptance_criteria,
                    animation_name=animation_name,
                )
'''
    if text.count(old) != 2:
        raise RuntimeError(
            "ExecutionController verifier call count was not exactly two."
        )
    text = text.replace(old, new)

    old_warning = '''            "Task-level acceptance remains unverified: the current "
            "TaskVerifier does not enforce TaskDefinition.acceptance_criteria."
'''
    new_warning = '''            "Task-level acceptance criteria were forwarded to TaskVerifier; "
            "criteria without objective confirmation remain unverified."
'''
    if text.count(old_warning) != 2:
        raise RuntimeError(
            "ExecutionController acceptance warning count was not exactly two."
        )
    text = text.replace(old_warning, new_warning)
    contents[controller] = text

    # Add a regression test for tuple criteria and fail-closed status.
    test_verifier = "tests/test_task_verifier.py"
    text = contents[test_verifier]
    addition = '''

async def test_acceptance_criteria_without_deterministic_evidence_need_review(
    tmp_path,
):
    project = tmp_path / "Character.rigby"
    project.write_text("test", encoding="utf-8")

    runtime = FakeRuntime()
    result = await TaskVerifier(runtime).verify(
        "Inspect project structure",
        str(project),
        acceptance_criteria=(
            "Report structure.",
            "Animation plays correctly.",
        ),
    )

    assert result["acceptance_status"] == "needs_review"
    assert result["status"] == "needs_review"
    assert [item["criterion"] for item in result["criteria_results"]] == [
        "Report structure.",
        "Animation plays correctly.",
    ]
    assert all(
        item["status"] == "needs_review"
        for item in result["criteria_results"]
    )
    assert any("Acceptance criteria remain unverified" in item
               for item in result["warnings"])


def test_acceptance_criteria_reject_invalid_values(tmp_path):
    project = tmp_path / "Character.rigby"
    project.write_text("test", encoding="utf-8")

    import pytest

    verifier = TaskVerifier(FakeRuntime())
    with pytest.raises(TypeError):
        awaitable = verifier.verify(
            "Inspect project", str(project), acceptance_criteria={"goal": "x"}
        )
        # Calling the coroutine is not needed to validate its arguments;
        # async function body executes when awaited.
        import asyncio
        asyncio.run(awaitable)
'''
    if "test_acceptance_criteria_without_deterministic_evidence_need_review" in text:
        raise RuntimeError("Verifier regression test already exists.")
    text = text.rstrip() + addition + "\n"
    contents[test_verifier] = text

    # Update the controller verifier fake and assert criteria forwarding.
    test_controller = "tests/test_execution_controller.py"
    text = contents[test_controller]

    old = '''    class Verifier:
        async def verify(self, task, project_path, animation_name=None):
            return {"status": "passed", "passed": ["structure"]}

    instance, _ = controller(verifier=Verifier())
    report = run(instance.run(make_task(), project_path="TestCharacter"))

    assert report.verification["status"] == "passed"
'''
    new = '''    class Verifier:
        def __init__(self):
            self.criteria = None

        async def verify(
            self,
            task,
            project_path,
            acceptance_criteria=None,
            animation_name=None,
        ):
            self.criteria = acceptance_criteria
            return {
                "status": "needs_review",
                "acceptance_status": "needs_review",
                "passed": ["structure"],
            }

    verifier = Verifier()
    instance, _ = controller(verifier=verifier)
    report = run(instance.run(make_task(), project_path="TestCharacter"))

    assert verifier.criteria == ("Report structure.",)
    assert report.verification["status"] == "needs_review"
'''
    text = replace_once(
        text, old, new, "ExecutionController criteria forwarding regression"
    )
    contents[test_controller] = text

    # Verify patch syntax before touching project files.
    for rel, text in contents.items():
        compile(text, rel, "exec")
        report.append(f"PATCH PREPARED: {rel}\n")

    BACKUP.mkdir(parents=True, exist_ok=False)
    for rel, path in paths.items():
        destination = BACKUP / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
    backed_up = True
    report.append("BACKUP: complete\n")

    try:
        for rel, path in paths.items():
            newline, bom = formats[rel]
            write_text(path, contents[rel], newline, bom)

        report.append("\nSOURCE PATCH: written\n")
        for rel, path in paths.items():
            report.append(f"AFTER {rel}: {sha(path)}\n")

        py = sys.executable
        run_command(
            [
                py, "-m", "pytest",
                "tests/test_task_verifier.py",
                "tests/test_execution_controller.py",
                "-q",
            ],
            "TARGETED TESTS",
        )

        run_command(
            [py, "-m", "pytest", "-q"],
            "FULL TEST SUITE",
        )

        run_command(
            ["git", "diff", "--check"],
            "GIT DIFF CHECK",
        )

        report.append("\nRESULT: SUCCESS\n")
        report.append("No MCP Server or original Rigby2D files were accessed.\n")

    except Exception:
        report.append("\nPATCH OR TEST FAILURE: restoring original files.\n")
        for rel, path in paths.items():
            source = BACKUP / rel
            if source.is_file():
                shutil.copy2(source, path)

        restore_ok = True
        for rel, path in paths.items():
            actual = sha(path)
            expected = EXPECTED[rel]
            report.append(f"RESTORE {rel}: {actual}\n")
            if actual != expected:
                restore_ok = False

        report.append(
            "ROLLBACK: " + ("verified\n" if restore_ok else "FAILED\n")
        )
        if not restore_ok:
            raise RuntimeError("Rollback hash verification failed.")
        raise

except Exception:
    report.append("\nERROR:\n")
    report.append(traceback.format_exc())
    report.append("\nRESULT: FAILED\n")

finally:
    REPORT.write_text("".join(report), encoding="utf-8")

if not any(line == "RESULT: SUCCESS\n" for line in report):
    raise RuntimeError(
        f"V5.0-E patch failed. See report: {REPORT}"
    )

print(f"REPORT={REPORT}")
print(f"BACKUP={BACKUP}")
print("RESULT=SUCCESS")
