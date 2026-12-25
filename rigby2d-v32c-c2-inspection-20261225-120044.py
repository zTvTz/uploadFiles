import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")

TARGETS = [
    "src/rigby2d_agent/tool_execution_loop.py",
    "tests/test_tool_execution_loop.py",
    "src/rigby2d_agent/model_escalation_flow.py",
    "src/rigby2d_agent/model_escalation_session.py",
    "src/rigby2d_agent/llm_client.py",
]

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def source_segment(lines, node):
    return "".join(lines[node.lineno - 1:node.end_lineno])

def relevant_test(name):
    words = (
        "tool", "call", "run", "batch", "duplicate", "mcp",
        "error", "response", "invalid", "cancel", "round",
        "limit", "finish", "message", "callback",
    )
    return any(word in name.lower() for word in words)

output = []

for rel in TARGETS:
    path = ROOT / rel
    output.append("=" * 100)
    output.append(f"FILE: {rel}")
    output.append(f"EXISTS: {path.is_file()}")

    if not path.is_file():
        output.append("MISSING")
        continue

    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    output.append(f"SHA256: {digest(path)}")
    output.append(f"BYTES: {len(raw)}")

    tree = ast.parse(text, filename=rel)
    lines = text.splitlines(keepends=True)

    if rel.endswith("tool_execution_loop.py"):
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in (
                "ToolExecutionLoop", "ToolExecutionResult"
            ):
                output.append(f"\n### CLASS {node.name}")
                output.append(source_segment(lines, node))

    elif rel.endswith("test_tool_execution_loop.py"):
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if relevant_test(node.name):
                    output.append(f"\n### TEST/FUNCTION {node.name}")
                    output.append(source_segment(lines, node))
            elif isinstance(node, ast.ClassDef):
                output.append(f"\n### TEST CLASS {node.name}")
                output.append(source_segment(lines, node))

    elif rel.endswith("model_escalation_flow.py"):
        for node in tree.body:
            if isinstance(node, ast.ClassDef) or isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                output.append(f"\n### {type(node).__name__} {node.name}")
                output.append(source_segment(lines, node))

    elif rel.endswith("model_escalation_session.py"):
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "ModelEscalationSession":
                output.append("\n### ModelEscalationSession")
                output.append(source_segment(lines, node))

    elif rel.endswith("llm_client.py"):
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name in (
                "ToolCall", "ToolSpec", "LLMMessage", "LLMRequest", "LLMResponse"
            ):
                output.append(f"\n### CLASS {node.name}")
                output.append(source_segment(lines, node))

report = "\n".join(output)
out = ROOT.parent.parent / "杂物" / "uploadFiles" / "rigby2d-v32c-c2-inspection-report.txt"
out.write_text(report, encoding="utf-8")
print(report)
print(f"\nREPORT_PATH: {out}")
