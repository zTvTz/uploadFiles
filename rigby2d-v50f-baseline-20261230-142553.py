import ast
import hashlib
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(os.environ["RIGBY_V50F_REPORT"])

FILES = [
    "src/rigby2d_agent/task_verifier.py",
    "src/rigby2d_agent/execution_controller.py",
    "tests/test_task_verifier.py",
    "tests/test_execution_controller.py",
]

def emit(value=""):
    with REPORT.open("a", encoding="utf-8") as f:
        f.write(str(value) + "\n")

def main():
    REPORT.write_text(
        "V5.0-F patch baseline\nREAD ONLY\n",
        encoding="utf-8"
    )
    for relative in FILES:
        path = ROOT / relative
        emit("\n===== " + relative + " =====")
        if not path.is_file():
            raise FileNotFoundError(str(path))
        raw = path.read_bytes()
        emit("SHA256: " + hashlib.sha256(raw).hexdigest())
        source = raw.decode("utf-8-sig")
        tree = ast.parse(source)
        lines = source.splitlines()

        if relative.endswith("task_verifier.py"):
            wanted = {"_record", "_extract_payload", "verify"}
            classes = {"TaskVerifier"}
        elif relative.endswith("execution_controller.py"):
            wanted = {"run", "_resume_unlocked"}
            classes = {"ExecutionController"}
        else:
            wanted = set()
            classes = set()

        if classes:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in classes:
                    for child in node.body:
                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name in wanted:
                            emit(
                                "\n--- {}.{} lines {}-{} ---".format(
                                    node.name, child.name,
                                    child.lineno, child.end_lineno
                                )
                            )
                            for number in range(child.lineno, child.end_lineno + 1):
                                emit("{:5d}: {}".format(number, lines[number - 1]))

        if relative.endswith("test_task_verifier.py") or relative.endswith("test_execution_controller.py"):
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    segment = ast.get_source_segment(source, node) or ""
                    if any(term in segment.lower() for term in (
                        "acceptance", "needs_review", "verifier",
                        "inspect_project", "validate_project"
                    )):
                        emit(
                            "\n--- TEST BLOCK lines {}-{} ---".format(
                                node.lineno, node.end_lineno
                            )
                        )
                        for number in range(node.lineno, node.end_lineno + 1):
                            emit("{:5d}: {}".format(number, lines[number - 1]))

    emit("\nBASELINE COMPLETE. No project files modified.")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        with REPORT.open("a", encoding="utf-8") as f:
            f.write("\nFATAL\n" + traceback.format_exc())
        raise