import inspect
import dataclasses
import importlib

TARGETS = {
    "ExecutionController": "rigby2d_agent.execution_controller",
    "DynamicPlanner": "rigby2d_agent.dynamic_planner",
    "TaskVerifier": "rigby2d_agent.task_verifier",
    "ToolRetriever": "rigby2d_agent.tool_retriever",
    "TaskUnderstanding": "rigby2d_agent.task_understanding",
    "MCPRuntime": "rigby2d_agent.mcp_runtime",
}

print("========== PYTHON ==========")
import sys
print(sys.executable)

for symbol, module_name in TARGETS.items():
    print(f"\n========== {symbol} ==========")
    try:
        module = importlib.import_module(module_name)
        obj = getattr(module, symbol)
        print("MODULE:", module_name)
        try:
            print("SIGNATURE:", inspect.signature(obj))
        except Exception as exc:
            print("SIGNATURE_ERROR:", repr(exc))

        if dataclasses.is_dataclass(obj):
            print("DATACLASS_FIELDS:")
            for field in dataclasses.fields(obj):
                print(" ", field.name, "default=", repr(field.default),
                      "default_factory=", repr(field.default_factory))

        for method_name in ("run", "plan", "verify", "__init__"):
            method = getattr(obj, method_name, None)
            if method is not None:
                try:
                    print(f"{method_name.upper()}:", inspect.signature(method))
                except Exception:
                    pass

    except Exception as exc:
        print("IMPORT_OR_LOOKUP_ERROR:", type(exc).__name__, str(exc))

print("\n========== TASK SCHEMA CONSTANTS ==========")
try:
    module = importlib.import_module("rigby2d_agent.task_understanding")
    for name in dir(module):
        if "SCHEMA" in name.upper() or "VERSION" in name.upper():
            value = getattr(module, name)
            if isinstance(value, (str, int, float, bool, dict, list, tuple)):
                print(name, "=", repr(value)[:1500])
except Exception as exc:
    print("ERROR:", repr(exc))
