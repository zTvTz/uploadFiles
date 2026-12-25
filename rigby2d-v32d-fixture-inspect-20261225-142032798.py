import ast
import inspect
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
FILES = [
    "src/rigby2d_agent/model_tier_coordinator.py",
    "src/rigby2d_agent/llm_client.py",
    "src/rigby2d_agent/model_escalation.py",
    "src/rigby2d_agent/tool_execution_loop.py",
    "tests/test_model_tier_coordinator.py",
    "tests/test_model_escalation_session.py",
    "tests/test_tool_execution_escalation.py",
]

for rel in FILES:
    path = ROOT / rel
    print("\n" + "=" * 90)
    print("FILE:", rel)
    if not path.is_file():
        print("MISSING")
        continue

    raw = path.read_bytes()
    src = raw.decode("utf-8-sig")
    print("SHA256:", hashlib.sha256(raw).hexdigest())
    lines = src.splitlines()

    try:
        tree = ast.parse(src)
        print("AST: PASS")
    except SyntaxError as exc:
        print("AST: FAIL", repr(exc))
        continue

    # Imports and top-level declarations establish exact constructors.
    print("\n[IMPORTS / TOP-LEVEL DECLARATIONS]")
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            print(f"{node.lineno}: {ast.get_source_segment(src, node)}")
        elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            print(f"{node.lineno}: {type(node).__name__} {node.name}")

    # Print only relevant definitions and test helper bodies.
    wanted = {
        "ModelTierCoordinator", "ModelEndpoint", "ModelTier",
        "ModelUsagePolicy", "FakeClient", "local_endpoint",
        "cloud_endpoint", "request", "response", "escalation_call",
        "assistant_tool", "assistant_final", "FakeMCP",
        "retrieval", "test_session_starts_local_and_continues_on_cloud_after_acceptance",
        "test_accepted_escalation_continues_without_counting_as_mcp",
    }

    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted:
            start = node.lineno
            end = getattr(node, "end_lineno", start)
            print(f"\n--- {node.name}: {start}-{end} ---")
            for number, line in enumerate(lines[start - 1:end], start):
                print(f"{number:5}: {line}")

print("\nINSPECTION COMPLETE")
