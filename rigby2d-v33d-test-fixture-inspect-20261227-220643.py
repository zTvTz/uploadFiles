from pathlib import Path
import ast
import hashlib
import inspect
import sys

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(sys.argv[1])

TARGETS = {
    "tests/test_execution_controller.py": [
        "_make_interrupted_resume_task",
        "_resume_controller",
        "_authorize_resume",
        "_install_c3_restorable_session",
        "test_c3_resume_renews_long_running_handoff_and_completes_it",
        "test_c3_lease_renewal_failure_cancels_and_preserves_claim",
    ],
    "src/rigby2d_agent/task_state.py": [
        "authorize_interrupted_task_resume",
        "recover_interrupted",
    ],
}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def extract(path, names):
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    lines = source.splitlines()
    found = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in names:
                found.append((node.name, node.lineno, node.end_lineno))

    found.sort(key=lambda item: item[1])
    output = [
        f"FILE: {path.relative_to(ROOT).as_posix()}",
        f"SHA256: {digest(path)}",
        ""
    ]

    for name, start, end in found:
        output.append(f"### {name} [{start}-{end}]")
        output.extend(
            f"{index}: {lines[index - 1]}"
            for index in range(start, end + 1)
        )
        output.append("")

    missing = sorted(set(names) - {item[0] for item in found})
    if missing:
        output.append("MISSING SYMBOLS: " + ", ".join(missing))

    return "\n".join(output)

parts = [
    "V3.3-D TEST FIXTURE INSPECTION",
    f"PROJECT: {ROOT}",
    ""
]

for relative, names in TARGETS.items():
    path = ROOT / relative
    if not path.is_file():
        raise FileNotFoundError(path)
    parts.append(extract(path, names))

OUT.write_text("\n".join(parts), encoding="utf-8")
print(f"REPORT={OUT}")
print(f"REPORT_SHA256={digest(OUT)}")
