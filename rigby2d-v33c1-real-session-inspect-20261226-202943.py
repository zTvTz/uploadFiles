from pathlib import Path
import hashlib
import re

root = Path(r"D:\AIProjects\Rigby2D-Agent")
src = root / "src" / "rigby2d_agent"
tests = root / "tests"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

print("=== PROJECT ===")
print(root)
print()

patterns = (
    "class ModelEscalationSession",
    "class ModelTierCoordinator",
    "class ModelUsagePolicy",
    "def request_escalation",
    "ModelEscalationSession(",
    "ModelTierCoordinator(",
)

for folder in (src, tests):
    print(f"\n=== SEARCH ROOT: {folder.relative_to(root)} ===")
    for path in sorted(folder.rglob("*.py")):
        try:
            content = path.read_text(encoding="utf-8")
        except Exception:
            continue
        matched = [p for p in patterns if p in content]
        if not matched:
            continue

        print(f"\n--- FILE: {path.relative_to(root)} ---")
        print(f"SHA256: {sha(path)}")
        lines = content.splitlines()

        selected = set()
        for i, line in enumerate(lines):
            if any(p in line for p in patterns):
                start = max(0, i - 12)
                end = min(len(lines), i + 75)
                selected.update(range(start, end))

        previous = -2
        for i in sorted(selected):
            if i > previous + 1:
                print("...")
            print(f"{i+1:5}: {lines[i]}")
            previous = i

print("\n=== END ===")