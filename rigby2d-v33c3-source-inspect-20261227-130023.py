from pathlib import Path
import ast
import hashlib
import sys
import traceback

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUTPUT = Path(r"D:\杂物\uploadFiles")
STAMP = sys.argv[1]
REPORT = OUTPUT / f"rigby2d-v33c3-source-inspect-{STAMP}.txt"

TARGETS = {
    "src/rigby2d_agent/execution_controller.py": [
        "ExecutionController",
    ],
    "src/rigby2d_agent/tool_execution_loop.py": [
        "ToolExecutionLoop",
    ],
    "src/rigby2d_agent/model_escalation_handoff.py": [
        "ModelEscalationHandoffStore",
        "ModelEscalationHandoff",
    ],
    "src/rigby2d_agent/model_escalation_session.py": [
        "ModelEscalationSession",
    ],
    "tests/test_execution_controller.py": [
        None,
    ],
    "tests/test_tool_execution_loop.py": [
        None,
    ],
    "tests/test_model_escalation_handoff.py": [
        None,
    ],
}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def extract(path, class_names):
    raw = path.read_bytes()
    source = raw.decode("utf-8")
    lines = source.splitlines()
    tree = ast.parse(source)
    output = []

    if class_names == [None]:
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = node.name.lower()
                if any(k in name for k in (
                    "handoff", "resume", "escalat", "interrupt",
                    "lease", "claim", "cancel", "recover",
                    "progress", "complete", "fail", "success",
                )):
                    output.append((node.name, node.lineno, node.end_lineno))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        name = child.name.lower()
                        if any(k in name for k in (
                            "handoff", "resume", "escalat", "interrupt",
                            "lease", "claim", "cancel", "recover",
                            "progress", "complete", "fail", "success",
                        )):
                            output.append((
                                f"{node.name}.{child.name}",
                                child.lineno,
                                child.end_lineno,
                            ))
    else:
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in class_names:
                output.append((f"class {node.name}", node.lineno, node.end_lineno))
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        output.append((
                            f"{node.name}.{child.name}",
                            child.lineno,
                            child.end_lineno,
                        ))

    # Include complete class bodies for production files, and focused test
    # functions for test files. Merge overlapping ranges.
    ranges = []
    if class_names != [None]:
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in class_names:
                ranges.append((node.lineno, node.end_lineno, node.name))
    else:
        for name, start, end in output:
            ranges.append((start, end, name))

    ranges.sort()
    merged = []
    for start, end, name in ranges:
        if merged and start <= merged[-1][1] + 1:
            old_start, old_end, names = merged[-1]
            merged[-1] = (old_start, max(old_end, end), names + [name])
        else:
            merged.append((start, end, [name]))

    body = []
    for start, end, names in merged:
        body.append(
            f"\n--- LINES {start}-{end}: {', '.join(names)} ---\n"
        )
        body.extend(
            f"{i}: {lines[i-1]}\n"
            for i in range(start, end + 1)
        )

    return raw, "".join(body), output

def main():
    report = [
        "V3.3-C3 SOURCE INSPECTION",
        f"Project: {PROJECT}",
        "READ_ONLY: true",
        "No project files are modified by this collector.",
    ]

    for relative, class_names in TARGETS.items():
        path = PROJECT / relative
        if not path.is_file():
            raise FileNotFoundError(str(path))

        raw, body, symbols = extract(path, class_names)
        report.append(f"\n\n===== FILE: {relative} =====")
        report.append(f"SIZE: {len(raw)}")
        report.append(f"SHA256: {sha(raw)}")
        report.append("SYMBOLS:")
        report.extend(f"  {name} [{start}-{end}]" for name, start, end in symbols)
        report.append(body)

    REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"REPORT: {REPORT}")
    print(f"REPORT_SHA256: {sha(REPORT.read_bytes())}")
    print("INSPECTION_RESULT: PASS")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise
