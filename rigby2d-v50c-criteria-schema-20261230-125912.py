import ast
import hashlib
from pathlib import Path

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(r"D:/杂物/uploadFiles/rigby2d-v50c-criteria-schema-20261230-125912.txt")

def main():
    files = []
    for base in ("src", "tests"):
        folder = ROOT / base
        if folder.exists():
            files.extend(folder.rglob("*.py"))

    sections = []
    for path in sorted(files):
        try:
            raw = path.read_bytes()
            source = raw.decode("utf-8-sig")
            tree = ast.parse(source)
        except Exception:
            continue

        lines = source.splitlines()
        matches = []

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "TaskDefinition":
                matches.append(("CLASS TaskDefinition", node.lineno, node.end_lineno))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in {"to_dict", "from_dict", "__post_init__"}:
                    if "acceptance" in ast.get_source_segment(source, node) or node.name == "from_dict":
                        matches.append((node.name, node.lineno, node.end_lineno))

        for index, line in enumerate(lines):
            if "acceptance_criteria" in line:
                matches.append(("acceptance_criteria reference", index + 1, index + 1))

        if not matches:
            continue

        sections.append("\n" + "=" * 88)
        sections.append("FILE: " + str(path.relative_to(ROOT)))
        sections.append("SHA256: " + hashlib.sha256(raw).hexdigest())

        ranges = []
        for label, start, end in matches:
            ranges.append((max(1, start - 12), min(len(lines), end + 18), label))

        merged = []
        for start, end, label in sorted(ranges):
            if merged and start <= merged[-1][1] + 2:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end),
                              merged[-1][2] + "; " + label)
            else:
                merged.append((start, end, label))

        for start, end, label in merged:
            sections.append(f"\n--- {label}, lines {start}-{end} ---")
            for number in range(start, end + 1):
                sections.append(f"{number:5}: {lines[number - 1]}")

    report = "\n".join(sections)
    OUT.write_text(report, encoding="utf-8")
    print("REPORT:", OUT)
    print("SHA256:", hashlib.sha256(OUT.read_bytes()).hexdigest())
    print("LINES:", len(report.splitlines()))

if __name__ == "__main__":
    main()