import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
TARGETS = [
    "src/rigby2d_agent/model_tier_coordinator.py",
    "src/rigby2d_agent/model_escalation.py",
    "tests/test_model_tier_coordinator.py",
    "tests/test_model_escalation.py",
]

KEYWORDS = (
    "FakeClient",
    "local_endpoint",
    "cloud_endpoint",
    "ModelUsagePolicy",
    "ModelTierCoordinator",
    "ModelEscalation",
    "CancelledError",
    "policy",
    "fallback",
    "concurr",
)

def source_segment(lines, start, end):
    return "".join(lines[start - 1:end])

def main():
    output = []

    for relative in TARGETS:
        path = ROOT / relative
        if not path.is_file():
            output.append(f"\nMISSING: {relative}")
            continue

        raw = path.read_bytes()
        text = raw.decode("utf-8-sig")
        lines = text.splitlines(keepends=True)

        output.append("\n" + "=" * 100)
        output.append(f"FILE: {relative}")
        output.append(f"SIZE: {len(raw)}")
        output.append(f"SHA256: {hashlib.sha256(raw).hexdigest()}")
        output.append("=" * 100)

        if relative.endswith("model_tier_coordinator.py"):
            output.append("\n--- IMPORTS / MODULE CONSTANTS ---")
            tree = ast.parse(text)
            for node in tree.body:
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    output.append(source_segment(
                        lines, node.lineno, node.end_lineno
                    ))
                elif isinstance(node, ast.Assign):
                    names = {
                        target.id for target in node.targets
                        if isinstance(target, ast.Name)
                    }
                    if names.intersection({
                        "ModelUsagePolicy",
                        "ModelTier",
                        "EventCallback",
                    }):
                        output.append(source_segment(
                            lines, node.lineno, node.end_lineno
                        ))
                elif isinstance(node, ast.ClassDef) and node.name in {
                    "ModelUsagePolicy",
                    "ModelTier",
                    "ModelTierConfigurationError",
                    "ModelTierUnavailableError",
                }:
                    output.append(
                        f"\n--- CLASS {node.name} "
                        f"({node.lineno}-{node.end_lineno}) ---"
                    )
                    output.append(source_segment(
                        lines, node.lineno, node.end_lineno
                    ))

        elif relative.endswith("model_escalation.py"):
            output.append("\n--- IMPORTS ---")
            tree = ast.parse(text)
            for node in tree.body:
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    output.append(source_segment(
                        lines, node.lineno, node.end_lineno
                    ))

        else:
            output.append("\n--- TEST HELPERS / TEST INVENTORY ---")
            tree = ast.parse(text)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = node.name.lower()
                    if (
                        name.startswith("test_")
                        or any(key.lower() in name for key in KEYWORDS)
                    ):
                        output.append(
                            f"{node.name}: lines {node.lineno}-{node.end_lineno}"
                        )
                elif isinstance(node, ast.ClassDef):
                    output.append(
                        f"CLASS {node.name}: lines "
                        f"{node.lineno}-{node.end_lineno}"
                    )

            output.append("\n--- RELEVANT SOURCE WINDOWS ---")
            selected = set()
            for index, line in enumerate(lines, start=1):
                if any(key.lower() in line.lower() for key in KEYWORDS):
                    lo = max(1, index - 5)
                    hi = min(len(lines), index + 12)
                    selected.add((lo, hi))

            merged = []
            for lo, hi in sorted(selected):
                if merged and lo <= merged[-1][1] + 2:
                    merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
                else:
                    merged.append((lo, hi))

            for lo, hi in merged:
                output.append(f"\n--- lines {lo}-{hi} ---")
                output.append(source_segment(lines, lo, hi))

    report = "\n".join(output)
    print(report)

if __name__ == "__main__":
    main()
