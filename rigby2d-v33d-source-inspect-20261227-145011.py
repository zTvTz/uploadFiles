from pathlib import Path
import ast
import hashlib
import json
import subprocess
import traceback
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUTPUT = Path(r"D:\杂物\uploadFiles")
STAMP = Path(__file__).stem.rsplit("-", 1)[-1]
REPORT = OUTPUT / f"rigby2d-v33d-source-inspect-{STAMP}.txt"

FILES = [
    "src/rigby2d_agent/execution_controller.py",
    "src/rigby2d_agent/model_escalation_handoff.py",
    "src/rigby2d_agent/model_escalation_session.py",
    "tests/test_execution_controller.py",
    "tests/test_model_escalation_handoff.py",
]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(args):
    p = subprocess.run(
        args, cwd=PROJECT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    return p.returncode, p.stdout

def main():
    lines = [
        "V3.3-D SOURCE INSPECTION",
        f"Time: {datetime.now().isoformat(timespec='seconds')}",
        f"Project: {PROJECT}",
        "",
    ]

    for rel in FILES:
        path = PROJECT / rel
        if not path.is_file():
            raise FileNotFoundError(path)
        lines += [
            f"FILE {rel}",
            f"SHA256 {sha(path)}",
            f"BYTES {path.stat().st_size}",
        ]

        if path.suffix == ".py":
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            lines.append("SYMBOLS")
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    lines.append(
                        f"  {type(node).__name__} {node.name} "
                        f"lines={node.lineno}-{getattr(node, 'end_lineno', node.lineno)}"
                    )

            if rel.endswith("execution_controller.py"):
                names = {
                    "_restore_resume_handoff",
                    "_run_with_handoff_lease",
                    "_resume_unlocked",
                }
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
                        segment = source.splitlines()
                        lines.append(f"\nSOURCE {node.name}")
                        lines.extend(
                            f"{i + 1}: {segment[i]}"
                            for i in range(node.lineno - 1, node.end_lineno)
                        )

            if rel.endswith("test_execution_controller.py"):
                wanted = (
                    "handoff", "lease", "resume", "persistence",
                    "cancel", "interrupted", "fencing", "reclaim",
                )
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                        if any(word in node.name.lower() for word in wanted):
                            segment = source.splitlines()
                            lines.append(f"\nTEST {node.name}")
                            lines.extend(
                                f"{i + 1}: {segment[i]}"
                                for i in range(node.lineno - 1, node.end_lineno)
                            )

            if rel.endswith("test_model_escalation_handoff.py"):
                wanted = (
                    "claim", "renew", "reclaim", "complete",
                    "abandon", "expired", "fencing", "concurrent",
                )
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                        if any(word in node.name.lower() for word in wanted):
                            segment = source.splitlines()
                            lines.append(f"\nTEST {node.name}")
                            lines.extend(
                                f"{i + 1}: {segment[i]}"
                                for i in range(node.lineno - 1, node.end_lineno)
                            )

        lines.append("")

    code, output = run(["git", "status", "--short"])
    lines += ["GIT_STATUS_EXIT", str(code), output, ""]

    code, output = run([
        str(PROJECT / ".venv" / "Scripts" / "python.exe"),
        "-m", "pytest", "--collect-only", "-q",
        "tests/test_execution_controller.py",
        "tests/test_model_escalation_handoff.py",
    ])
    lines += ["TEST_COLLECTION_EXIT", str(code), output, ""]

    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nREPORT: {REPORT}")
    return 0 if code == 0 else 1

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        traceback.print_exc()
        raise
