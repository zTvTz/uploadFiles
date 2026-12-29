from pathlib import Path
import hashlib
import subprocess
import sys

project = Path(r"D:\AIProjects\Rigby2D-Agent")
report = Path(sys.argv[1])

targets = [
    "src/rigby2d_agent/task_verifier.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "src/rigby2d_agent/execution_controller.py",
    "src/rigby2d_agent/mcp_runtime.py",
    "src/rigby2d_agent/tool_permissions.py",
    "tests/test_task_verifier.py",
    "tests/test_tool_execution_loop.py",
]

patterns = (
    "verify", "isError", "success", "failure", "result",
    "artifact", "output", "screenshot", "image", "visual",
    "scene", "animation", "project_path", "validation",
    "expected_schema",
)

lines = [
    "RIGBY2D V5.0 RESULT VERIFICATION INSPECTION",
    f"Project: {project}",
    "Scope: READ ONLY",
    "",
]

def add(value=""):
    lines.append(str(value))

try:
    result = subprocess.run(
        ["git", "status", "--short"],
        cwd=project, capture_output=True, text=True
    )
    add("===== GIT STATUS =====")
    add(f"EXIT={result.returncode}")
    add(result.stdout)
    add(result.stderr)

    add("===== TARGET FILES =====")
    for relative in targets:
        path = project / relative
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            add(f"FOUND | {relative} | SHA256={digest}")
        else:
            add(f"MISSING | {relative}")

    add("")
    add("===== SOURCE REVIEW =====")
    source_dir = project / "src" / "rigby2d_agent"
    files = sorted(source_dir.rglob("*.py"))

    for relative in targets:
        if relative.startswith("tests/"):
            path = project / relative
            if path.is_file():
                files.append(path)

    files = sorted(set(files))

    for path in files:
        content = path.read_text(encoding="utf-8-sig").splitlines()
        matched = [
            i for i, line in enumerate(content)
            if any(p.lower() in line.lower() for p in patterns)
        ]
        if not matched:
            continue

        add("")
        add(f"--- {path.relative_to(project)} ---")
        shown = set()

        for index in matched:
            start = max(0, index - 3)
            end = min(len(content), index + 6)
            key = (start, end)
            if key in shown:
                continue
            shown.add(key)

            add(f"Lines {start + 1}-{end}")
            for i in range(start, end):
                add(f"{i + 1:5}: {content[i]}")

    add("")
    add("===== TEST INVENTORY =====")
    test_dir = project / "tests"

    if test_dir.is_dir():
        for path in sorted(test_dir.rglob("test_*.py")):
            if not any(
                p in path.name.lower()
                for p in ("verif", "result", "execution",
                          "integration", "visual", "image", "screenshot")
            ):
                continue

            add(f"--- {path.relative_to(project)} ---")
            for number, line in enumerate(
                path.read_text(encoding="utf-8-sig").splitlines(), 1
            ):
                if "def test_" in line or "class Test" in line:
                    add(f"{number}: {line.strip()}")

    add("")
    add("INSPECTION=SUCCESS")
    add("PROJECT_SOURCE_MODIFIED=NO")
    add("MCP_SERVER_ACCESSED=NO")

except Exception as exc:
    add(f"INSPECTION=FAILED: {type(exc).__name__}: {exc}")
    report.write_text("\n".join(lines), encoding="utf-8-sig")
    raise

report.write_text("\n".join(lines), encoding="utf-8-sig")
print(f"INSPECTION=SUCCESS")
print(f"REPORT={report}")