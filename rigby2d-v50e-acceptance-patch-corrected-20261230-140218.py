import ast
import hashlib
import os
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(os.environ["RIGBY_V50E_REPORT"])
STAMP = os.environ["RIGBY_V50E_STAMP"]

BASELINES = {
    "src/rigby2d_agent/task_verifier.py":
        "0040ef01d957fded2e284a24206e791042c9af489447f8e39a632bc1a28656a8",
    "src/rigby2d_agent/execution_controller.py":
        "388bac932b045504e1774441392cf0342ce1a4b84d458712ba45169f84034c8a",
    "tests/test_task_verifier.py":
        "a318533054ba789febf66f2439ff702e7ef27329d5b2aa0eee673abe9263dfa4",
    "tests/test_execution_controller.py":
        "43d5bd0b5c2f20ead06a8974b3f9d17626ccbde777d5e0bc8b07ff5d96c36645",
}

BACKUP = ROOT / "backups" / ("v50e-acceptance-criteria-" + STAMP)
original_bytes = {}
modified_text = {}
newline_styles = {}

def log(message):
    with REPORT.open("a", encoding="utf-8") as f:
        f.write(str(message) + "\n")

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def read_source(relative):
    path = ROOT / relative
    raw = path.read_bytes()
    original_bytes[relative] = raw
    newline_styles[relative] = b"\r\n" if b"\r\n" in raw else b"\n"
    text = raw.decode("utf-8")
    return text.replace("\r\n", "\n")

def write_source(relative, text):
    path = ROOT / relative
    data = text.replace("\r\n", "\n").replace(
        "\n", newline_styles[relative].decode("ascii")
    ).encode("utf-8")
    path.write_bytes(data)

def parse(text, label):
    try:
        return ast.parse(text)
    except SyntaxError as exc:
        raise RuntimeError(
            f"{label}: AST parse failed at {exc.lineno}:{exc.offset}: {exc}"
        )

def node_lines(text, node):
    return text.splitlines(keepends=True)[node.lineno - 1:node.end_lineno]

def replace_node(text, node, replacement):
    lines = text.splitlines(keepends=True)
    start = node.lineno - 1
    end = node.end_lineno
    replacement_lines = replacement.splitlines(keepends=True)
    if replacement and not replacement.endswith("\n"):
        replacement_lines[-1] += "\n"
    lines[start:end] = replacement_lines
    return "".join(lines)

def insert_after_node(text, node, insertion):
    lines = text.splitlines(keepends=True)
    index = node.end_lineno
    lines[index:index] = insertion.splitlines(keepends=True)
    return "".join(lines)

def insert_before_node(text, node, insertion):
    lines = text.splitlines(keepends=True)
    index = node.lineno - 1
    lines[index:index] = insertion.splitlines(keepends=True)
    return "".join(lines)

def find_class(tree, name):
    matches = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.ClassDef) and n.name == name
    ]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one class {name}; found {len(matches)}")
    return matches[0]

def find_method(cls, name):
    matches = [
        n for n in cls.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and n.name == name
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected one method {name}; found {len(matches)}"
        )
    return matches[0]

def patch_task_verifier(text):
    tree = parse(text, "task_verifier.py")
    cls = find_class(tree, "TaskVerifier")
    verify = find_method(cls, "verify")

    args = [
        a for a in verify.args.args
        if a.arg == "acceptance_criteria"
    ]
    if len(args) != 1 or args[0].annotation is None:
        raise RuntimeError("verify() acceptance_criteria argument not unique.")

    annotation = args[0].annotation
    lines = text.splitlines(keepends=True)
    line_index = annotation.lineno - 1
    line = lines[line_index]
    start = annotation.col_offset
    end = annotation.end_col_offset
    lines[line_index] = (
        line[:start]
        + "tuple[str, ...] | list[str] | None"
        + line[end:]
    )
    text = "".join(lines)

    tree = parse(text, "task_verifier.py after annotation update")
    cls = find_class(tree, "TaskVerifier")
    verify = find_method(cls, "verify")

    validation_nodes = []
    for node in verify.body:
        if isinstance(node, ast.If):
            segment = ast.get_source_segment(text, node) or ""
            if (
                "acceptance_criteria" in segment
                and "Mapping" in segment
                and "TypeError" in segment
            ):
                validation_nodes.append(node)

    if len(validation_nodes) != 1:
        raise RuntimeError(
            "Expected exactly one old acceptance_criteria type guard; "
            f"found {len(validation_nodes)}"
        )

    normalization = (
        "        if acceptance_criteria is None:\n"
        "            criteria = ()\n"
        "        elif isinstance(acceptance_criteria, (tuple, list)) and all(\n"
        "            isinstance(item, str) and item.strip()\n"
        "            for item in acceptance_criteria\n"
        "        ):\n"
        "            criteria = tuple(item.strip() for item in acceptance_criteria)\n"
        "        else:\n"
        "            raise TypeError(\n"
        "                'acceptance_criteria must be a list or tuple of non-empty strings.'\n"
        "            )\n"
    )
    text = replace_node(text, validation_nodes[0], normalization)

    tree = parse(text, "task_verifier.py after criteria normalization")
    cls = find_class(tree, "TaskVerifier")
    verify = find_method(cls, "verify")

    result_assignments = []
    for node in verify.body:
        if not isinstance(node, ast.Assign):
            continue
        targets_result = any(
            isinstance(target, ast.Name) and target.id == "result"
            for target in node.targets
        )
        value = node.value
        is_factory = (
            isinstance(value, ast.Call)
            and isinstance(value.func, ast.Attribute)
            and value.func.attr == "_make_result"
        )
        if targets_result and is_factory:
            result_assignments.append(node)

    if len(result_assignments) != 1:
        raise RuntimeError(
            f"Expected one result initialization; found {len(result_assignments)}"
        )

    criteria_records = (
        "        result['acceptance_criteria'] = []\n"
        "        for index, criterion in enumerate(criteria, start=1):\n"
        "            result['acceptance_criteria'].append({\n"
        "                'criterion': criterion,\n"
        "                'status': 'needs_review',\n"
        "            })\n"
        "            self._record(\n"
        "                result,\n"
        "                f'acceptance_criterion_{index}',\n"
        "                'unknown',\n"
        "                f'验收条件尚未自动验证：{criterion}',\n"
        "            )\n"
        "        if criteria:\n"
        "            result['warnings'].append(\n"
        "                'Task-level acceptance criteria were recorded but remain unverified.'\n"
        "            )\n"
    )
    text = insert_after_node(text, result_assignments[0], criteria_records)

    tree = parse(text, "task_verifier.py before final status guard")
    cls = find_class(tree, "TaskVerifier")
    verify = find_method(cls, "verify")

    if not verify.body or not isinstance(verify.body[-1], ast.Return):
        raise RuntimeError("verify() does not end with a return statement.")
    final_return = verify.body[-1]
    if not (
        isinstance(final_return.value, ast.Name)
        and final_return.value.id == "result"
    ):
        raise RuntimeError("verify() final return is not return result.")

    final_guard = (
        "        if criteria and result['status'] == 'passed':\n"
        "            result['status'] = 'needs_review'\n"
    )
    text = insert_before_node(text, final_return, final_guard)

    parse(text, "task_verifier.py final")
    return text

def patch_controller(text):
    tree = parse(text, "execution_controller.py")
    cls = find_class(tree, "ExecutionController")
    parent = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[child] = node

    targets = []
    for node in ast.walk(cls):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and func.attr == "verify"
            and isinstance(func.value, ast.Attribute)
            and func.value.attr == "task_verifier"
        ):
            continue
        owner = parent.get(node)
        while owner is not None and not isinstance(
            owner, (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            owner = parent.get(owner)
        if owner is None or owner.name not in ("run", "_resume_unlocked"):
            continue
        if any(k.arg == "acceptance_criteria" for k in node.keywords):
            raise RuntimeError(
                f"{owner.name} already has acceptance_criteria keyword."
            )
        animation = [
            k for k in node.keywords if k.arg == "animation_name"
        ]
        if len(animation) != 1:
            raise RuntimeError(
                f"{owner.name} animation_name keyword not unique."
            )
        targets.append((owner.name, animation[0]))

    names = sorted(name for name, _ in targets)
    if names != ["_resume_unlocked", "run"]:
        raise RuntimeError(
            f"Expected verify calls in run and _resume_unlocked; found {names}"
        )

    lines = text.splitlines(keepends=True)
    insertions = []
    for owner_name, keyword in targets:
        line = lines[keyword.lineno - 1]
        prefix = line[:len(line) - len(line.lstrip())]
        insertions.append((
            keyword.lineno - 1,
            prefix + "acceptance_criteria=definition.acceptance_criteria,\n"
        ))

    for index, value in sorted(insertions, reverse=True):
        lines.insert(index, value)

    patched = "".join(lines)
    tree = parse(patched, "execution_controller.py after forwarding")
    cls = find_class(tree, "ExecutionController")

    count = 0
    for node in ast.walk(cls):
        if isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "verify"
                and isinstance(func.value, ast.Attribute)
                and func.value.attr == "task_verifier"
            ):
                if sum(
                    1 for k in node.keywords
                    if k.arg == "acceptance_criteria"
                ) != 1:
                    raise RuntimeError(
                        "A verifier call does not have exactly one criteria keyword."
                    )
                count += 1

    if count != 2:
        raise RuntimeError(f"Expected two patched verifier calls; found {count}")
    return patched

def patch_controller_test(text):
    tree = parse(text, "test_execution_controller.py")
    target = [
        n for n in tree.body
        if isinstance(n, ast.FunctionDef)
        and n.name == "test_verifier_result_is_reported_but_acceptance_is_not_claimed"
    ]
    if len(target) != 1:
        raise RuntimeError(
            f"Expected one verifier forwarding test; found {len(target)}"
        )

    replacement = (
        "def test_verifier_result_is_reported_but_acceptance_is_not_claimed():\n"
        "    class Verifier:\n"
        "        async def verify(\n"
        "            self, task, project_path, animation_name=None,\n"
        "            acceptance_criteria=None,\n"
        "        ):\n"
        "            return {\n"
        "                'status': 'passed',\n"
        "                'passed': ['structure'],\n"
        "                'acceptance_criteria': acceptance_criteria,\n"
        "            }\n"
        "\n"
        "    instance, _ = controller(verifier=Verifier())\n"
        "    report = run(instance.run(make_task(), project_path='TestCharacter'))\n"
        "\n"
        "    assert report.verification['status'] == 'passed'\n"
        "    assert report.verification['acceptance_criteria'] == ('Report structure.',)\n"
        "    assert report.status == 'needs_review', report.errors\n"
        "    assert any('acceptance' in item.lower() for item in report.warnings)\n"
    )
    return replace_node(text, target[0], replacement)

def patch_verifier_test(text):
    tree = parse(text, "test_task_verifier.py")
    if any(
        isinstance(n, ast.FunctionDef)
        and n.name == "test_acceptance_criteria_are_recorded_as_unverified"
        for n in tree.body
    ):
        raise RuntimeError("Acceptance criteria regression test already exists.")

    addition = (
        "\n\n"
        "@pytest.mark.asyncio\n"
        "async def test_acceptance_criteria_are_recorded_as_unverified(tmp_path):\n"
        "    project = tmp_path / 'Character.rigby'\n"
        "    project.write_text('test', encoding='utf-8')\n"
        "\n"
        "    result = await TaskVerifier(FakeRuntime()).verify(\n"
        "        'Inspect project structure',\n"
        "        str(project),\n"
        "        acceptance_criteria=(\n"
        "            'Report structure.',\n"
        "            'Report validation warnings.',\n"
        "        ),\n"
        "    )\n"
        "\n"
        "    assert result['status'] == 'needs_review'\n"
        "    assert result['acceptance_criteria'] == [\n"
        "        {'criterion': 'Report structure.', 'status': 'needs_review'},\n"
        "        {'criterion': 'Report validation warnings.', 'status': 'needs_review'},\n"
        "    ]\n"
        "    assert not any(\n"
        "        item.startswith('acceptance_criterion_')\n"
        "        for item in result['passed']\n"
        "    )\n"
    )
    patched = text.rstrip() + addition + "\n"
    parse(patched, "test_task_verifier.py after regression test")
    return patched

def run_command(args, label):
    log("")
    log("===== " + label + " =====")
    log("COMMAND: " + " ".join(str(x) for x in args))
    proc = subprocess.run(
        args,
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log(proc.stdout)
    log("EXIT CODE: " + str(proc.returncode))
    if proc.returncode != 0:
        raise RuntimeError(label + " failed with exit code " + str(proc.returncode))

def main():
    REPORT.write_text(
        "Rigby2D-Agent V5.0-E acceptance criteria patch\n"
        "Project: " + str(ROOT) + "\n"
        "Timestamp: " + STAMP + "\n\n",
        encoding="utf-8",
    )

    log("===== BASELINE HASH CHECK =====")
    for relative, expected in BASELINES.items():
        path = ROOT / relative
        if not path.is_file():
            raise RuntimeError("Missing source file: " + relative)
        raw = path.read_bytes()
        actual = sha256(raw)
        log(relative + " " + actual)
        if actual != expected:
            raise RuntimeError(
                "Baseline SHA256 mismatch for " + relative
                + "; expected " + expected + "; got " + actual
            )

    log("===== AST PATCH PREPARATION =====")
    for relative in BASELINES:
        modified_text[relative] = read_source(relative)

    modified_text["src/rigby2d_agent/task_verifier.py"] = patch_task_verifier(
        modified_text["src/rigby2d_agent/task_verifier.py"]
    )
    modified_text["src/rigby2d_agent/execution_controller.py"] = patch_controller(
        modified_text["src/rigby2d_agent/execution_controller.py"]
    )
    modified_text["tests/test_task_verifier.py"] = patch_verifier_test(
        modified_text["tests/test_task_verifier.py"]
    )
    modified_text["tests/test_execution_controller.py"] = patch_controller_test(
        modified_text["tests/test_execution_controller.py"]
    )

    log("===== PRE-WRITE SYNTAX AND CONTRACT CHECK =====")
    for relative, text in modified_text.items():
        parse(text, relative)
        log("AST OK: " + relative)

    controller_tree = parse(
        modified_text["src/rigby2d_agent/execution_controller.py"],
        "controller final check",
    )
    controller_cls = find_class(controller_tree, "ExecutionController")
    call_count = 0
    for node in ast.walk(controller_cls):
        if isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "verify"
                and isinstance(func.value, ast.Attribute)
                and func.value.attr == "task_verifier"
            ):
                if sum(
                    1 for k in node.keywords
                    if k.arg == "acceptance_criteria"
                ) != 1:
                    raise RuntimeError("Verifier call forwarding check failed.")
                call_count += 1
    if call_count != 2:
        raise RuntimeError("Expected exactly two verifier call sites.")

    log("PRE-WRITE CHECKS PASSED. No source files have been written yet.")

    if BACKUP.exists():
        raise RuntimeError("Backup directory already exists: " + str(BACKUP))
    BACKUP.mkdir(parents=True)

    for relative, raw in original_bytes.items():
        destination = BACKUP / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)

    log("BACKUP CREATED: " + str(BACKUP))

    try:
        for relative, text in modified_text.items():
            write_source(relative, text)
            log("WROTE: " + relative)

        log("===== POST-WRITE HASHES =====")
        for relative in BASELINES:
            actual = sha256((ROOT / relative).read_bytes())
            log(relative + " " + actual)

        python = ROOT / ".venv" / "Scripts" / "python.exe"
        run_command(
            [
                str(python), "-m", "pytest",
                "tests/test_task_verifier.py",
                "tests/test_execution_controller.py",
                "-q",
            ],
            "TARGETED TESTS",
        )

        run_command(
            [str(python), "-m", "pytest", "-q"],
            "FULL TEST SUITE",
        )

        run_command(
            ["git", "diff", "--check"],
            "GIT DIFF CHECK",
        )

        log("")
        log("RESULT: SUCCESS")
        log("Backup: " + str(BACKUP))
        log("All four source files were patched and all quality gates passed.")

    except Exception:
        log("")
        log("PATCH OR QUALITY GATE FAILED. STARTING AUTOMATIC ROLLBACK.")
        log(traceback.format_exc())

        rollback_errors = []
        for relative, raw in original_bytes.items():
            try:
                (ROOT / relative).write_bytes(raw)
                actual = sha256((ROOT / relative).read_bytes())
                expected = sha256(raw)
                if actual != expected:
                    raise RuntimeError("Rollback hash mismatch.")
                log("ROLLBACK VERIFIED: " + relative + " " + actual)
            except Exception as exc:
                rollback_errors.append(relative + ": " + str(exc))
                log("ROLLBACK ERROR: " + relative + ": " + str(exc))

        if rollback_errors:
            log("RESULT: ROLLBACK_FAILED")
            raise RuntimeError("; ".join(rollback_errors))

        log("RESULT: FAILED_AND_ROLLED_BACK")
        raise

if __name__ == "__main__":
    try:
        main()
    except Exception:
        log("FATAL: " + traceback.format_exc())
        sys.exit(1)