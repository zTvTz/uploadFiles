from pathlib import Path
import sys

src = Path(sys.argv[1]).read_text(encoding="utf-8-sig")
dst = Path(sys.argv[2])

old1 = 'assert session.requests[1].messages[1].tool_calls[0].id == "escalate-1"'
new1 = 'assert session.requests[1].messages[2].tool_calls[0].id == "escalate-1"'

old2 = 'assert session.requests[1].messages[2].role == "tool"'
new2 = 'assert session.requests[1].messages[3].role == "tool"'

if src.count(old1) != 1 or src.count(old2) != 1:
    raise RuntimeError("Expected test assertion anchors not found uniquely.")

src = src.replace(old1, new1, 1).replace(old2, new2, 1)
compile(src, str(dst), "exec")
dst.write_text(src, encoding="utf-8", newline="\n")
print("Corrected test assertions:", dst)
