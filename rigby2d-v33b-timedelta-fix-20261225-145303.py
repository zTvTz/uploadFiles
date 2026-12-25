from pathlib import Path
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import traceback
from datetime import datetime

project = Path(r"D:\AIProjects\Rigby2D-Agent")
out = Path(r"D:\杂物\uploadFiles")
module = project / "src/rigby2d_agent/model_escalation_handoff.py"
tests = project / "tests/test_model_escalation_handoff.py"

runner = Path(sys.argv[0])
report = Path(sys.argv[1])
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
backup = out / f"v33b-timedelta-backup-{stamp}"

expected = {
    module: "236EBFFE3C3AF7D2F85E0F119ACB4F5E0BB20C85B2D4C17C08F6EEC18E758B10",
    tests: "87DAFC0CA2836B8DE66CECC4FB073389971BC9512304E8421898F23B59241811",
}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()

def run(args):
    result = subprocess.run(
        args, cwd=project, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    return result.returncode, result.stdout

lines = []
changed = []
rollback = False

try:
    for path, digest in expected.items():
        actual = sha(path)
        lines.append(f"PRECHECK {path.name}: {actual}")
        if actual != digest:
            raise RuntimeError(
                f"Unexpected source state for {path.name}; refusing to patch."
            )

    source = module.read_text(encoding="utf-8")
    tree = ast.parse(source)

    imports = [
        node for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "datetime"
    ]
    if len(imports) != 1:
        raise RuntimeError(
            f"Expected one datetime import, found {len(imports)}."
        )

    node = imports[0]
    aliases = [item.name for item in node.names]

    if "timedelta" in aliases:
        raise RuntimeError("timedelta is already imported; refusing duplicate patch.")

    import_line = source.splitlines()[node.lineno - 1]
    if not import_line.startswith("from datetime import "):
        raise RuntimeError("Datetime import format differs from expected.")

    new_line = import_line.rstrip() + ", timedelta"
    source_lines = source.splitlines(keepends=True)
    source_lines[node.lineno - 1] = new_line + (
        "\r\n" if source_lines[node.lineno - 1].endswith("\r\n") else "\n"
    )
    updated_source = "".join(source_lines)
    ast.parse(updated_source)

    backup.mkdir(parents=True, exist_ok=False)
    shutil.copy2(module, backup / module.name)
    shutil.copy2(tests, backup / tests.name)

    temp = module.with_name(module.name + ".timedelta.tmp")
    try:
        temp.write_text(updated_source, encoding="utf-8", newline="")
        os.replace(temp, module)
    finally:
        if temp.exists():
            temp.unlink()

    changed.append(module)
    lines.append(f"PATCHED IMPORT: {new_line}")
    lines.append(f"MODULE SHA256: {sha(module)}")

    code, output = run([
        sys.executable, "-m", "pytest",
        "tests/test_model_escalation_handoff.py", "-q"
    ])
    lines.append("\n=== TARGETED TESTS ===\n" + output)
    if code != 0:
        raise RuntimeError(f"Targeted tests failed with exit code {code}.")

    code, output = run([sys.executable, "-m", "pytest", "-q"])
    lines.append("\n=== FULL TEST SUITE ===\n" + output)
    if code != 0:
        raise RuntimeError(f"Full test suite failed with exit code {code}.")

    ast.parse(module.read_text(encoding="utf-8"))
    ast.parse(tests.read_text(encoding="utf-8"))
    lines.append("\nAST: PASS")

    code, output = run(["git", "diff", "--check"])
    lines.append("\n=== GIT DIFF CHECK ===\n" + output)
    if code != 0:
        raise RuntimeError(f"git diff --check failed with exit code {code}.")

    lines.append("\nROLLBACK: NOT REQUIRED")
    lines.append(f"BACKUP: {backup}")
    lines.append(f"FINAL MODULE SHA256: {sha(module)}")
    lines.append(f"TEST FILE SHA256 (unchanged): {sha(tests)}")

except Exception:
    lines.append("\n=== FAILURE ===\n" + traceback.format_exc())
    if changed and backup.exists():
        for path in reversed(changed):
            original = backup / path.name
            if original.exists():
                shutil.copy2(original, path)
        rollback = True
        lines.append("\nROLLBACK: EXECUTED")
        for path in expected:
            lines.append(f"RESTORED {path.name}: {sha(path)}")
    else:
        lines.append("\nROLLBACK: NOT NEEDED; SOURCE WAS NOT MODIFIED")

finally:
    report.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nREPORT: {report}")

if any("=== FAILURE ===" in line for line in lines):
    sys.exit(2)
