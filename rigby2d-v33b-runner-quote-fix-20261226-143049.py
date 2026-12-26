from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")

old = '''    assert unchanged.claim_id == "worker-a"


    # Syntax validation before touching source.
'''

new = '''    assert unchanged.claim_id == "worker-a"
'''

if text.count(old) != 1:
    raise RuntimeError(
        "Expected exactly one missing-quote location; "
        f"found {text.count(old)}. Runner unchanged."
    )

text = text.replace(old, new, 1)

path.write_text(text, encoding="utf-8", newline="\n")
compile(text, str(path), "exec")

print("MISSING TRIPLE QUOTE FIX: PASS")
print("RUNNER PYTHON SYNTAX: PASS")