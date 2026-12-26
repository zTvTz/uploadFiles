from pathlib import Path
import ast
import hashlib
import subprocess

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(r"D:\杂物\uploadFiles")
STAMP = "20261226-145052-642"
REPORT = OUT / f"rigby2d-v33c-interface-inspection-{STAMP}.txt"

TARGETS = {
    "execution_controller.py": {
        "ExecutionController",
    },
    "tool_execution_loop.py": {
        "ToolExecutionLoop",
    },
    "task_state.py": {
        "TaskStateStore",
    },
    "model_escalation_session.py": {
        "ModelEscalationSession",
    },
    "model_escalation_handoff.py": {
        "ModelEscalationHandoffStore",
        "ModelEscalationHandoff",
    },
}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def segment(lines, start, end):
    return "".join(lines[start - 1:end])

out = []
out.append("V3.3-C INTERFACE INSPECTION")
out.append("PROJECT: " + str(ROOT))
out.append("")

for filename, wanted_classes in TARGETS.items():
    path = ROOT / "src" / "rigby2d_agent" / filename
    out.append("=" * 88)
    out.append("FILE: " + str(path))

    if not path.is_file():
        out.append("MISSING")
        continue

    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines(keepends=True)
    tree = ast.parse(raw, filename=str(path))

    out.append("SHA256: " + sha(path))
    out.append("LINE_COUNT: " + str(len(lines)))
    out.append("")
    out.append("[IMPORTS]")
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out.append(segment(lines, node.lineno, node.end_lineno).rstrip())

    found = set()
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name not in wanted_classes:
            continue

        found.add(node.name)
        out.append("")
        out.append("-" * 88)
        out.append("CLASS: " + node.name)
        out.append(segment(lines, node.lineno, min(node.lineno + 3, node.end_lineno)).rstrip())

        for member in node.body:
            if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                signature = segment(lines, member.lineno, min(member.body[0].lineno - 1, member.end_lineno))
                out.append("")
                out.append(
                    f"METHOD {member.name} lines {member.lineno}-{member.end_lineno}"
                )
                out.append(signature.rstrip())

                key = member.name.lower()
                selected = (
                    node.name in {"ExecutionController", "ToolExecutionLoop"}
                    and any(word in key for word in (
                        "execute", "resume", "retry", "recover", "escalat",
                        "handoff", "step", "run", "task", "interrupt",
                    ))
                ) or (
                    node.name == "TaskStateStore"
                    and any(word in key for word in (
                        "load", "save", "resume", "retry", "recover",
                        "authorize", "transition", "progress",
                    ))
                ) or node.name in {
                    "ModelEscalationSession",
                    "ModelEscalationHandoffStore",
                    "ModelEscalationHandoff",
                }

                if selected:
                    out.append("[METHOD BODY]")
                    out.append(segment(lines, member.lineno, member.end_lineno).rstrip())

    missing = wanted_classes - found
    if missing:
        out.append("")
        out.append("CLASSES NOT FOUND: " + ", ".join(sorted(missing)))

out.append("")
out.append("=" * 88)
out.append("RELEVANT CROSS-FILE REFERENCES")
for filename in (
    "execution_controller.py",
    "tool_execution_loop.py",
    "task_state.py",
):
    path = ROOT / "src" / "rigby2d_agent" / filename
    if not path.is_file():
        continue
    lines = path.read_text(encoding="utf-8").splitlines()
    out.append("")
    out.append("FILE: " + filename)
    for number, line in enumerate(lines, 1):
        low = line.lower()
        if any(term in low for term in (
            "modelescalation", "escalation_handoff", "authorize_interrupted",
            "recover_interrupted", "record_step_progress",
            "authorize_interrupted_task_resume",
            "authorize_interrupted_step_retry",
        )):
            start = max(1, number - 2)
            end = min(len(lines), number + 3)
            out.append(f"LINES {start}-{end}")
            out.extend(
                f"{i}: {lines[i-1]}"
                for i in range(start, end + 1)
            )

try:
    p = subprocess.run(
        ["git", "status", "--short"],
        cwd=str(ROOT),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    out.append("")
    out.append("GIT STATUS EXIT: " + str(p.returncode))
    out.append(p.stdout)
except Exception as exc:
    out.append("GIT STATUS ERROR: " + repr(exc))

REPORT.write_text("\n".join(out) + "\n", encoding="utf-8")
print("REPORT:", REPORT)
print("REPORT_BYTES:", REPORT.stat().st_size)
print("INSPECTED_FILES:")
for filename in TARGETS:
    path = ROOT / "src" / "rigby2d_agent" / filename
    if path.is_file():
        print(filename, sha(path))
