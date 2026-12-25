import ast
import hashlib
from pathlib import Path

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = {
    "src/rigby2d_agent/model_tier_coordinator.py": {
        "ModelTierEndpoint", "ModelTier", "ModelUsagePolicy",
    },
    "src/rigby2d_agent/tool_execution_loop.py": {
        "ToolExecutionLoop", "ToolExecutionResult",
    },
    "tests/test_tool_execution_escalation.py": {
        "READ_ONLY", "retrieval", "tool_call", "escalation_call",
        "assistant_tool", "assistant_final", "FakeMCP",
    },
    "tests/test_model_escalation_session.py": {
        "make_local", "make_cloud", "make_coordinator",
    },
}

for rel, wanted in targets.items():
    path = root / rel
    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source)

    print("\n" + "=" * 88)
    print("FILE:", rel)
    print("SHA256:", hashlib.sha256(raw).hexdigest())
    print("AST: PASS")

    nodes = [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in wanted
    ]
    for node in sorted(nodes, key=lambda item: item.lineno):
        start = node.lineno
        end = getattr(node, "end_lineno", start)
        print(f"\n--- {node.name}: {start}-{end} ---")
        for number, line in enumerate(lines[start - 1:end], start):
            print(f"{number:5}: {line}")

print("\nANCHOR INSPECTION COMPLETE")
