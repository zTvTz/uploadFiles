import ast
import inspect
import pathlib
import importlib

ROOT = pathlib.Path(r"D:\AIProjects\Rigby2D-Agent\src\rigby2d_agent")

print("========== TASK DEFINITION SEARCH ==========")
for path in ROOT.glob("*.py"):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "TaskDefinition":
                print("FILE:", path.name)
                print("CLASS:")
                print(ast.get_source_segment(path.read_text(encoding="utf-8-sig"), node))
    except Exception as exc:
        print("SCAN_ERROR:", path.name, repr(exc))

print("\n========== EXECUTION CONTROLLER IMPORTS ==========")
try:
    mod = importlib.import_module("rigby2d_agent.execution_controller")
    print(inspect.getsource(mod)[:10000])
except Exception as exc:
    print("ERROR:", repr(exc))

print("\n========== MCP RUNTIME PUBLIC METHODS ==========")
try:
    mod = importlib.import_module("rigby2d_agent.mcp_runtime")
    cls = mod.MCPRuntime
    for name in dir(cls):
        if name.startswith("_"):
            continue
        value = getattr(cls, name)
        if callable(value):
            try:
                print(name, inspect.signature(value))
            except Exception:
                print(name)
except Exception as exc:
    print("ERROR:", repr(exc))

print("\n========== LOCAL MODEL CLIENT FACTORIES ==========")
for path in ROOT.glob("*.py"):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = node.name.lower()
                if any(x in name for x in ("client", "provider", "runtime", "coordinator")):
                    print(path.name, node.name)
                    try:
                        print(ast.get_source_segment(path.read_text(encoding="utf-8-sig"), node)[:2500])
                    except Exception:
                        pass
    except Exception:
        pass
