from pathlib import Path
import sys

source_path = Path(sys.argv[1])
target_path = Path(sys.argv[2])

source = source_path.read_text(encoding="utf-8-sig")

# 修复补丁脚本中的换行转义：让 Python 字符串正确生成换行锚点。
source = source.replace(r"\\n", r"\n")

# 将具体类实例检查改为接口检查，允许符合协议的测试替身。
old_a = '"        if escalation_session is not None and not isinstance("'
old_b = '"escalation_session, ModelEscalationSession):\\n"'
new_a = (
    '"        if escalation_session is not None and not ('
    "callable(getattr(escalation_session, 'complete', None)) and "
    "callable(getattr(escalation_session, 'request_escalation', None)) and "
    "isinstance(getattr(escalation_session, 'escalated', None), bool)):\\n"
    '"'
)

if source.count(old_a) != 1 or source.count(old_b) != 1:
    raise RuntimeError("Session validation anchor mismatch; no patch script written.")

source = source.replace(old_a, new_a, 1)
source = source.replace(old_b, '""', 1)

compile(source, str(target_path), "exec")
target_path.write_text(source, encoding="utf-8", newline="\n")
print("FIXED PATCH SCRIPT:", target_path)
