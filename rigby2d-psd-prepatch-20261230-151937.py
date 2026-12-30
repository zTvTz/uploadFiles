from pathlib import Path
import hashlib

root = Path(r"D:\AIProjects\Rigby2D-Agent\src\rigby2d_agent")
files = {
    "llama_cpp_provider.py": ["timeout", "httpx", "AsyncClient", "complete"],
    "model_runtime_config.py": ["RIGBY_LOCAL_TIMEOUT", "LocalModelConfig", "timeout"],
    "execution_controller.py": ["def __init__", "event_callback", "ToolExecutionLoop", "ExecutionReport"],
    "task_understanding.py": ["max_output_tokens", "complete", "LLMRequest"],
    "tool_execution_loop.py": ["event_callback", "_emit", "call_tool"],
}
out = []
for name, terms in files.items():
    p = root / name
    out.append(f"\n===== {name} =====")
    if not p.is_file():
        out.append("FILE MISSING")
        continue
    lines = p.read_text(encoding="utf-8-sig").splitlines()
    out.append(f"SHA256: {hashlib.sha256(p.read_bytes()).hexdigest()}")
    found = set()
    for i, line in enumerate(lines):
        if any(term.lower() in line.lower() for term in terms):
            for n in range(max(0, i-3), min(len(lines), i+7)):
                if n not in found:
                    out.append(f"{n+1:5}: {lines[n]}")
                    found.add(n)
            out.append("-----")
out.append("\n===== PSD TARGET =====")
psd = Path(r"D:\AIProjects\RigbyProjects\TestCharacter_AgentDemo_20261230-151148\Character.psd")
out.append(f"EXISTS: {psd.is_file()}")
if psd.is_file():
    out.append(f"SIZE: {psd.stat().st_size}")
    out.append(f"SHA256: {hashlib.sha256(psd.read_bytes()).hexdigest()}")
print("\n".join(out))