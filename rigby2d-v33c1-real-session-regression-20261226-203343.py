from pathlib import Path
import ast
import hashlib
import shutil
import subprocess
import sys
import traceback
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
TARGET = PROJECT / "tests" / "test_model_escalation_session.py"
EXPECTED_SHA256 = "1f551a7cae34c583ba76b59eb4b02405ef1125cc8b0475ea0c9abe00d7e22538"
STAMP = "20261226-203343"
BACKUP_DIR = PROJECT / "backups" / f"v33c1-real-session-regression-{STAMP}"
REPORT = Path(r"D:\杂物\uploadFiles\rigby2d-v33c1-real-session-regression-20261226-203343.txt")
PYTHON = PROJECT / ".venv" / "Scripts" / "python.exe"

lines = []
original = None
backup = None
modified = False

def log(value=""):
    lines.append(str(value))
    print(value)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def run_command(args, label):
    log()
    log(f"=== {label} ===")
    result = subprocess.run(
        args,
        cwd=str(PROJECT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log(result.stdout.rstrip())
    log(f"EXIT_CODE={result.returncode}")
    return result.returncode

try:
    if not TARGET.is_file():
        raise RuntimeError(f"测试文件不存在：{TARGET}")
    if not PYTHON.is_file():
        raise RuntimeError(f"Python 不存在：{PYTHON}")

    original = TARGET.read_bytes()
    baseline = sha(original)
    log(f"TARGET={TARGET}")
    log(f"BASELINE_SHA256={baseline}")

    if baseline != EXPECTED_SHA256:
        raise RuntimeError(
            "测试文件哈希与检查报告不一致；拒绝覆盖可能已变化的文件。"
        )

    source = original.decode("utf-8-sig")
    names = (
        "test_real_session_before_accept_persists_before_state_transition",
        "test_real_session_persistence_failure_prevents_escalation",
        "test_real_session_rejection_does_not_call_before_accept",
    )
    for name in names:
        if name in source:
            raise RuntimeError(f"测试函数已存在，拒绝重复追加：{name}")

    addition = r'''

# V3.3-C1 production regression coverage:
# These tests use the real ModelEscalationSession implementation.

@pytest.mark.asyncio
async def test_real_session_before_accept_persists_before_state_transition():
    local = FakeClient(LLMResponse(
        message=LLMMessage(role="assistant", content="local response")
    ))
    cloud = FakeClient(LLMResponse(
        message=LLMMessage(role="assistant", content="cloud response")
    ))
    coordinator = make_coordinator(make_local(local), make_cloud(cloud))
    session = coordinator.create_escalation_session()

    await session.complete(make_request())
    observations = []

    def persist_before_accept(request, phase):
        observations.append({
            "escalated_during_callback": session.escalated,
            "request": request,
            "phase": phase,
        })

    accepted = session.request_escalation(
        make_escalation_request(),
        phase="execution",
        task_id="v33c1-real-session-success",
        before_accept=persist_before_accept,
    )

    assert accepted is True
    assert len(observations) == 1
    assert observations[0]["escalated_during_callback"] is False
    assert observations[0]["phase"] == "execution"
    assert session.escalated is True


@pytest.mark.asyncio
async def test_real_session_persistence_failure_prevents_escalation():
    local = FakeClient(LLMResponse(
        message=LLMMessage(role="assistant", content="local response")
    ))
    cloud = FakeClient(LLMResponse(
        message=LLMMessage(role="assistant", content="cloud response")
    ))
    coordinator = make_coordinator(make_local(local), make_cloud(cloud))
    session = coordinator.create_escalation_session()

    await session.complete(make_request())
    callback_observations = []

    def failed_persistence(request, phase):
        callback_observations.append(session.escalated)
        raise OSError("simulated handoff persistence failure")

    with pytest.raises(OSError, match="simulated handoff persistence failure"):
        session.request_escalation(
            make_escalation_request(),
            phase="execution",
            task_id="v33c1-real-session-failure",
            before_accept=failed_persistence,
        )

    assert callback_observations == [False]
    assert session.escalated is False


def test_real_session_rejection_does_not_call_before_accept():
    local = FakeClient(LLMResponse(
        message=LLMMessage(role="assistant", content="unused")
    ))
    cloud = FakeClient(LLMResponse(
        message=LLMMessage(role="assistant", content="unused")
    ))
    coordinator = make_coordinator(make_local(local), make_cloud(cloud))
    session = coordinator.create_escalation_session()
    callback_calls = []

    def persist_before_accept(request, phase):
        callback_calls.append((request, phase))

    accepted = session.request_escalation(
        make_escalation_request(),
        phase="execution",
        task_id="v33c1-real-session-ineligible",
        before_accept=persist_before_accept,
    )

    assert accepted is False
    assert callback_calls == []
    assert session.escalated is False
'''

    updated = source.rstrip() + "\n" + addition
    ast.parse(updated, filename=str(TARGET))

    BACKUP_DIR.mkdir(parents=True, exist_ok=False)
    backup = BACKUP_DIR / TARGET.name
    shutil.copy2(TARGET, backup)
    if sha(backup.read_bytes()) != baseline:
        raise RuntimeError("备份 SHA256 不匹配。")

    temp = TARGET.with_name(TARGET.name + ".v33c1.tmp")
    if temp.exists():
        raise RuntimeError(f"临时文件已存在：{temp}")
    temp.write_text(updated, encoding="utf-8", newline="\n")
    temp.replace(TARGET)
    modified = True

    updated_bytes = TARGET.read_bytes()
    log(f"BACKUP={backup}")
    log(f"UPDATED_SHA256={sha(updated_bytes)}")
    log(f"AST_CHECK=PASS")

    targeted = run_command(
        [str(PYTHON), "-m", "pytest", "-q",
         "tests/test_model_escalation_session.py"],
        "TARGETED REAL SESSION TESTS",
    )
    if targeted != 0:
        raise RuntimeError("定向测试失败。")

    full = run_command(
        [str(PYTHON), "-m", "pytest", "-q"],
        "FULL TEST SUITE",
    )
    if full != 0:
        raise RuntimeError("完整测试失败。")

    diff_check = run_command(
        ["git", "diff", "--check"],
        "GIT DIFF CHECK",
    )
    if diff_check != 0:
        raise RuntimeError("git diff --check 失败。")

    final_hash = sha(TARGET.read_bytes())
    log(f"FINAL_SHA256={final_hash}")
    log("PATCH_RESULT=PASS")
    log("ROLLBACK=NOT_REQUIRED")

except Exception as exc:
    log()
    log(f"ERROR={type(exc).__name__}: {exc}")
    log(traceback.format_exc())

    if modified and original is not None:
        try:
            TARGET.write_bytes(original)
            restored = sha(TARGET.read_bytes())
            log(f"ROLLBACK_SHA256={restored}")
            log(f"ROLLBACK={'PASS' if restored == sha(original) else 'FAIL'}")
        except Exception as rollback_exc:
            log(f"ROLLBACK_ERROR={rollback_exc}")
            log("ROLLBACK=FAIL")
    else:
        log("ROLLBACK=NOT_REQUIRED")

    log("PATCH_RESULT=FAIL")

finally:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

if not any(line == "PATCH_RESULT=PASS" for line in lines):
    sys.exit(1)
