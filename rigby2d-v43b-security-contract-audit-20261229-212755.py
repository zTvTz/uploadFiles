import ast
import hashlib
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUTPUT = Path(sys.argv[1])

FILES = [
    "src/rigby2d_agent/tool_permissions.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "src/rigby2d_agent/task_verifier.py",
    "src/rigby2d_agent/mcp_runtime.py",
    "src/rigby2d_agent/tool_validator.py",
    "tests/test_tool_execution_loop.py",
    "tests/test_task_verifier.py",
    "tests/test_v41_runtime_contract.py",
    "tests/test_execution_controller.py",
    "tests/test_local_tool_calling_integration.py",
    "tests/test_model_escalation_integration.py",
    "tests/test_model_tier_integration.py",
    "tests/test_tool_execution_escalation.py",
]

KEYWORDS = (
    "is_tool_permitted",
    "is_read_only_tool",
    "_permission_allowed",
    "_read_only",
    "expected_schema",
    "inputSchema",
    "schema drift",
    "schema missing",
    "annotations",
    "readOnlyHint",
    "destructiveHint",
    "unknown",
    "duplicate",
    "additionalProperties",
    "call_tool",
)

report = []

def emit(value=""):
    report.append(str(value))

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(args, label):
    emit("")
    emit("COMMAND: " + label)
    result = subprocess.run(
        args,
        cwd=str(PROJECT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    emit("EXIT=" + str(result.returncode))
    if result.stdout:
        emit(result.stdout.rstrip())
    if result.stderr:
        emit("STDERR:")
        emit(result.stderr.rstrip())
    return result.returncode

try:
    emit("RIGBY2D V4.3-B SECURITY CONTRACT AUDIT")
    emit("TIME=" + datetime.now().isoformat(timespec="seconds"))
    emit("PROJECT=" + str(PROJECT))
    emit("MODE=READ_ONLY")

    source_text = {}

    for relative in FILES:
        path = PROJECT / relative
        if not path.is_file():
            emit("MISSING_FILE=" + relative)
            continue

        raw = path.read_bytes()
        text = raw.decode("utf-8-sig")
        source_text[relative] = text

        emit("")
        emit("===== FILE: {} =====".format(relative))
        emit("SHA256=" + digest(path))
        emit("BYTES=" + str(len(raw)))

        try:
            ast.parse(text, filename=relative)
            emit("AST=PASS")
        except SyntaxError as exc:
            emit("AST=FAIL {}".format(exc))

        lines = text.splitlines()
        matched = set()

        for index, line in enumerate(lines):
            if any(keyword.lower() in line.lower() for keyword in KEYWORDS):
                start = max(0, index - 3)
                end = min(len(lines), index + 5)
                for n in range(start, end):
                    matched.add(n)

        if matched:
            emit("--- RELEVANT SOURCE CONTEXT ---")
            previous = -2
            for n in sorted(matched):
                if n > previous + 1:
                    emit("...")
                emit("{:5d}: {}".format(n + 1, lines[n]))
                previous = n
        else:
            emit("NO_KEYWORD_MATCHES")

    # 明确列出权限表的本地策略集合及数量。
    permissions = source_text.get(
        "src/rigby2d_agent/tool_permissions.py", ""
    )
    if permissions:
        emit("")
        emit("===== LOCAL PERMISSION POLICY SUMMARY =====")
        try:
            tree = ast.parse(permissions)
            for node in tree.body:
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = (
                        node.targets if isinstance(node, ast.Assign)
                        else [node.target]
                    )
                    for target in targets:
                        if isinstance(target, ast.Name) and target.id in (
                            "READ_ONLY_TOOL_NAMES",
                            "MUTATING_TOOL_NAMES",
                        ):
                            try:
                                value = ast.literal_eval(node.value)
                                emit("{}_COUNT={}".format(
                                    target.id, len(value)
                                ))
                                emit("{}={}".format(target.id, sorted(value)))
                            except Exception:
                                emit("{}=NON_LITERAL".format(target.id))
        except Exception:
            emit("POLICY_AST_INSPECTION=FAILED")
            emit(traceback.format_exc())

    # 运行与安全契约直接相关的测试文件。
    targeted = [
        "tests/test_tool_execution_loop.py",
        "tests/test_task_verifier.py",
        "tests/test_v41_runtime_contract.py",
        "tests/test_execution_controller.py",
        "tests/test_local_tool_calling_integration.py",
        "tests/test_model_escalation_integration.py",
        "tests/test_model_tier_integration.py",
        "tests/test_tool_execution_escalation.py",
    ]

    missing_tests = [
        name for name in targeted if not (PROJECT / name).is_file()
    ]
    if missing_tests:
        emit("MISSING_TEST_FILES=" + repr(missing_tests))
        raise RuntimeError("Required security test files are missing")

    if run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        + targeted,
        "V4.3-B security and integration tests"
    ) != 0:
        raise RuntimeError("Targeted security tests failed")

    emit("")
    emit("===== GIT WORKTREE CHECK =====")
    if run(
        ["git", "diff", "--check"],
        "Read-only whitespace check"
    ) != 0:
        raise RuntimeError("git diff --check failed")

    emit("")
    emit("===== FINAL FILE HASHES =====")
    for relative in FILES:
        path = PROJECT / relative
        if path.is_file():
            emit("{} {}".format(relative, digest(path)))

    emit("")
    emit("RESULT=SUCCESS")
    emit("SOURCE_MODIFIED=NO")

except Exception:
    emit("")
    emit("RESULT=FAILED")
    emit(traceback.format_exc())
    OUTPUT.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("REPORT=" + str(OUTPUT))
    print("RESULT=FAILED")
    sys.exit(1)

OUTPUT.write_text("\n".join(report) + "\n", encoding="utf-8")
print("REPORT=" + str(OUTPUT))
print("RESULT=SUCCESS")