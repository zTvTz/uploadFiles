from pathlib import Path
import ast
import hashlib

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")

TARGETS = [
    ROOT / "src/rigby2d_agent/model_tier_coordinator.py",
    ROOT / "src/rigby2d_agent/model_escalation_handoff.py",
    ROOT / "src/rigby2d_agent/execution_controller.py",
    ROOT / "tests/test_execution_controller.py",
    ROOT / "tests/test_model_escalation_handoff.py",
]

def emit(path):
    print("\n" + "=" * 110)
    print("FILE=" + str(path.relative_to(ROOT)))

    if not path.is_file():
        print("MISSING")
        return

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source)

    print("SHA256=" + hashlib.sha256(raw).hexdigest())
    print("BYTES=" + str(len(raw)))

    ranges = []

    if path.name == "model_tier_coordinator.py":
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in {
                "ModelUsagePolicy", "ModelTierEndpoint"
            }:
                ranges.append((max(1, node.lineno - 3),
                               min(len(lines), node.end_lineno + 4)))

    elif path.name == "model_escalation_handoff.py":
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "ModelEscalationHandoffStore":
                ranges.append((node.lineno, node.end_lineno))

    elif path.name == "execution_controller.py":
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == "_resume_unlocked":
                ranges.append((max(1, node.lineno + 215),
                               min(len(lines), node.end_lineno)))

    elif path.name == "test_execution_controller.py":
        # Controller construction helpers and resume/recovery-related tests.
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = node.name.lower()
                if any(k in name for k in (
                    "resume", "retry", "interrupt", "controller",
                    "make_", "fixture", "state_store"
                )):
                    ranges.append((max(1, node.lineno - 2),
                                   min(len(lines), node.end_lineno + 2)))

    elif path.name == "test_model_escalation_handoff.py":
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                ranges.append((max(1, node.lineno - 1),
                               min(len(lines), node.end_lineno + 1)))

    if not ranges:
        print("NO_MATCHING_NODES")
        return

    selected = set()
    for start, end in ranges:
        selected.update(range(start, end + 1))

    previous = None
    for number in sorted(selected):
        if previous is not None and number > previous + 1:
            print("...")
        print(f"{number:5}: {lines[number - 1]}")
        previous = number

for target in TARGETS:
    emit(target)
