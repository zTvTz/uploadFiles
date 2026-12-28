from pathlib import Path
import hashlib

root = Path(r"D:\AIProjects\Rigby2D-Agent")
out = Path(__import__("sys").argv[1])
rel = "src/rigby2d_agent/tool_execution_loop.py"
path = root / rel

if not path.is_file():
    raise SystemExit(f"Missing source: {path}")

data = path.read_bytes()
source = data.decode("utf-8-sig")
lines = [
    "RIGBY2D V4.1 TOOL EXECUTION LOOP SOURCE",
    f"FILE: {rel}",
    f"SHA256: {hashlib.sha256(data).hexdigest()}",
    f"LINES: {len(source.splitlines())}",
    "",
]
for number, line in enumerate(source.splitlines(), 1):
    lines.append(f"{number:5}: {line}")

out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"REPORT: {out}")
print(f"SHA256: {hashlib.sha256(out.read_bytes()).hexdigest()}")
