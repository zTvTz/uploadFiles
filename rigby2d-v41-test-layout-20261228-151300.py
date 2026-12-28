from pathlib import Path
import hashlib

root = Path(r"D:\AIProjects\Rigby2D-Agent")
out = Path(__import__("sys").argv[1])
lines = ["RIGBY2D V4.1 TEST LAYOUT", "READ ONLY"]

targets = [
    "src/rigby2d_agent/tool_validator.py",
    "tests/test_mcp_runtime.py",
    "tests/test_tool_execution_loop.py",
    "pyproject.toml",
    "pytest.ini",
    "setup.cfg",
]

for rel in targets:
    path = root / rel
    lines += ["", "=" * 90, f"FILE: {rel}", "=" * 90]
    if not path.is_file():
        lines.append("NOT FOUND")
        continue
    data = path.read_bytes()
    lines.append(f"SHA256: {hashlib.sha256(data).hexdigest()}")
    for n, line in enumerate(data.decode("utf-8-sig", "replace").splitlines(), 1):
        lines.append(f"{n:5}: {line}")

lines += ["", "=" * 90, "MCP TEST FILE DISCOVERY", "=" * 90]
tests = root / "tests"
for p in sorted(tests.rglob("test_*.py")):
    if any(s in p.name.lower() for s in ("mcp", "tool_execution", "validator")):
        lines.append(str(p.relative_to(root)))

out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"REPORT: {out}")
print(f"SHA256: {hashlib.sha256(out.read_bytes()).hexdigest()}")
