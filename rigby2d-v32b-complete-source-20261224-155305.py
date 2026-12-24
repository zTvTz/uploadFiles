from pathlib import Path
import hashlib
import sys

root = Path(r"D:\AIProjects\Rigby2D-Agent")
targets = [
    "src/rigby2d_agent/model_tier_coordinator.py",
    "src/rigby2d_agent/model_escalation.py",
    "tests/test_model_tier_coordinator.py",
    "tests/test_model_escalation.py",
]

print("RIGBY2D V3.2-B COMPLETE SOURCE INSPECTION")
print("ROOT:", root)
print("PYTHON:", sys.version)
print("=" * 100)

for relative in targets:
    path = root / relative
    print("\n" + "#" * 100)
    print("FILE:", relative)

    if not path.is_file():
        print("ERROR: FILE NOT FOUND")
        continue

    raw = path.read_bytes()
    content = raw.decode("utf-8-sig")
    print("SIZE:", len(raw))
    print("SHA256:", hashlib.sha256(raw).hexdigest())
    print("LINES:", len(content.splitlines()))
    print("-" * 100)
    print(content)
    print("\n" + "#" * 100)

print("\nINSPECTION COMPLETE")
