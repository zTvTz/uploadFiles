import ast
import hashlib
import sys
from pathlib import Path

project = Path(sys.argv[1])
report_path = Path(sys.argv[2])

targets = {
    "src/rigby2d_agent/model_tier_coordinator.py": {
        "classes": {
            "ModelTierEndpoint": None,
            "ModelTierCoordinator": [
                "__init__", "complete", "_call_cloud",
                "_emit", "_call_local"
            ],
        },
    },
    "src/rigby2d_agent/model_runtime_config.py": {
        "classes": {
            "ModelRuntimeConfig": None,
        },
        "functions": [
            "build_model_tier_coordinator_from_env",
            "_combine_event_callbacks",
        ],
    },
    "src/rigby2d_agent/tool_execution_loop.py": {
        "classes": {
            "ToolExecutionLoop": ["__init__", "run"],
        },
    },
    "src/rigby2d_agent/task_understanding.py": {
        "classes": {
            "TaskUnderstanding": ["understand"],
        },
    },
    "src/rigby2d_agent/dynamic_planner.py": {
        "classes": {
            "DynamicPlanner": ["_request_plan", "plan", "replan"],
        },
    },
    "src/rigby2d_agent/llm_client.py": {
        "classes": {
            "ToolCall": None,
            "ToolSpec": None,
            "LLMMessage": None,
            "LLMRequest": None,
            "LLMResponse": None,
        },
    },
    "src/rigby2d_agent/model_escalation.py": {
        "full": True,
    },
}

lines = []
def emit(value=""):
    lines.append(str(value))

def extract_node(source, node):
    segment = ast.get_source_segment(source, node)
    return segment if segment else ""

emit("V3.2-B READ-ONLY HANDOFF INSPECTION")
emit("Project: " + str(project))
emit("")

for relative, spec in targets.items():
    path = project / relative
    emit("=" * 100)
    emit("FILE: " + relative)

    if not path.is_file():
        emit("STATUS: MISSING")
        continue

    raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    emit("SIZE: " + str(len(raw)))
    emit("SHA256: " + hashlib.sha256(raw).hexdigest())

    if spec.get("full"):
        emit("--- FULL SOURCE ---")
        emit(source)
        continue

    try:
        tree = ast.parse(source, filename=relative)
    except SyntaxError as exc:
        emit("AST ERROR: " + repr(exc))
        continue

    requested_classes = spec.get("classes", {})
    requested_functions = set(spec.get("functions", []))
    found_classes = set()
    found_functions = set()

    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name in requested_classes:
            found_classes.add(node.name)
            methods = requested_classes[node.name]
            emit("")
            emit("--- CLASS: " + node.name + " ---")

            if methods is None:
                emit(extract_node(source, node))
                continue

            emit("CLASS HEADER:")
            emit("class " + node.name + ":")
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if child.name in methods:
                        emit("")
                        emit("--- METHOD: " + child.name + " ---")
                        emit(extract_node(source, child))

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in requested_functions:
                found_functions.add(node.name)
                emit("")
                emit("--- FUNCTION: " + node.name + " ---")
                emit(extract_node(source, node))

    emit("")
    emit("FOUND CLASSES: " + ", ".join(sorted(found_classes)))
    emit("MISSING CLASSES: " + ", ".join(sorted(set(requested_classes) - found_classes)))
    emit("FOUND FUNCTIONS: " + ", ".join(sorted(found_functions)))
    emit("MISSING FUNCTIONS: " + ", ".join(sorted(requested_functions - found_functions)))

report_path.write_text("\n".join(lines), encoding="utf-8")
print("REPORT: " + str(report_path))
print("REPORT_BYTES: " + str(report_path.stat().st_size))
print("REPORT_SHA256: " + hashlib.sha256(report_path.read_bytes()).hexdigest())
