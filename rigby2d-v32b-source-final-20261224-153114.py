import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")

TARGETS = [
    "src/rigby2d_agent/model_tier_coordinator.py",
    "src/rigby2d_agent/model_escalation.py",
    "src/rigby2d_agent/llm_client.py",
]

for relative in TARGETS:
    path = ROOT / relative
    print("=" * 100)
    print("FILE:", relative)

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    lines = source.splitlines()
    tree = ast.parse(source, filename=relative)

    print("SIZE:", len(raw))
    print("SHA256:", hashlib.sha256(raw).hexdigest())
    print()

    if relative.endswith("model_tier_coordinator.py"):
        selected = [
            node for node in tree.body
            if isinstance(node, (ast.ClassDef, ast.FunctionDef))
        ]
        for node in selected:
            if isinstance(node, ast.ClassDef) and node.name == "ModelTierCoordinator":
                print("--- ModelTierCoordinator ---")
                print("\n".join(lines[node.lineno - 1:node.end_lineno]))
            elif isinstance(node, ast.ClassDef) and node.name in {
                "ModelTierEndpoint", "ModelTierEvent",
            }:
                print(f"--- {node.name} ---")
                print("\n".join(lines[node.lineno - 1:node.end_lineno]))

    elif relative.endswith("model_escalation.py"):
        print("--- FULL SOURCE ---")
        print(source)

    else:
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in {
                "LLMMessage", "LLMRequest", "LLMResponse", "ToolCall",
            }:
                print(f"--- {node.name} ---")
                print("\n".join(lines[node.lineno - 1:node.end_lineno]))

    print()

print("READ-ONLY INSPECTION COMPLETE")
