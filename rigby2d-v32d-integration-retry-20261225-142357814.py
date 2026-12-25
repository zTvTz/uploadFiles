from pathlib import Path
import ast
import hashlib
import json
import shutil
import subprocess
import sys
import traceback
from datetime import datetime, timezone

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
TARGET = ROOT / "tests" / "test_model_escalation_integration.py"
BACKUP_ROOT = ROOT / "backups"
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
BACKUP = BACKUP_ROOT / f"v32d-integration-{STAMP}"
REPORT = Path(sys.argv[1])

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(command):
    print("\n>", " ".join(map(str, command)), flush=True)
    result = subprocess.run(
        command, cwd=ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    print(result.stdout, flush=True)
    print("EXIT:", result.returncode, flush=True)
    return result.returncode

source = r'''
from rigby2d_agent.llm_client import LLMMessage, LLMResponse, ToolCall
from rigby2d_agent.model_router import ModelEndpoint, ModelRouter
from rigby2d_agent.model_tier_coordinator import (
    ModelTier,
    ModelTierCoordinator,
    ModelTierEndpoint,
    ModelUsagePolicy,
)
from rigby2d_agent.model_escalation import MODEL_ESCALATION_TOOL_NAME
from rigby2d_agent.tool_execution_loop import ToolExecutionLoop


class ScriptedClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def complete(self, request):
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("Unexpected extra model request.")
        return self.responses.pop(0)


class RecordingMCP:
    def __init__(self):
        self.calls = []

    def get_tool(self, name):
        if name != "inspect_project":
            raise AssertionError(f"Unexpected tool lookup: {name}")
        return {
            "name": name,
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
            },
        }

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return {
            "tool": name,
            "isError": False,
            "content": [],
            "structuredContent": {"inspected": arguments["path"]},
        }


def tool_response(call):
    return LLMResponse(
        message=LLMMessage(role="assistant", tool_calls=(call,)),
        finish_reason="tool_calls",
    )


def final_response(content):
    return LLMResponse(
        message=LLMMessage(role="assistant", content=content),
        finish_reason="stop",
    )


def make_escalation_call():
    return ToolCall(
        id="escalate-integration-1",
        name=MODEL_ESCALATION_TOOL_NAME,
        arguments={
            "reason": "reasoning_limit",
            "unresolved_problem": "The local model cannot resolve the remaining constraint.",
            "attempted_approaches": ["Inspected the project artifact."],
            "remaining_objective": "Complete the requested analysis.",
            "context_summary": "The project inspection tool already ran successfully.",
        },
    )


def make_inspection_call():
    return ToolCall(
        id="inspect-integration-1",
        name="inspect_project",
        arguments={"path": "Character.psd"},
    )


@__import__('pytest').mark.asyncio
async def test_real_coordinator_session_escalates_with_context_without_replaying_mcp():
    local = ScriptedClient([
        tool_response(make_inspection_call()),
        tool_response(make_escalation_call()),
    ])
    cloud = ScriptedClient([
        final_response("Cloud continuation completed."),
    ])

    local_endpoint = ModelTierEndpoint(
        tier=ModelTier.LOCAL,
        model_id="local-qwen-test",
        provider="llama.cpp",
        client=local,
    )
    cloud_router = ModelRouter(
        primary=ModelEndpoint(
            provider="cloud-test",
            model_id="cloud-qwen-test",
            client=cloud,
        )
    )
    cloud_endpoint = ModelTierEndpoint(
        tier=ModelTier.CLOUD,
        model_id="cloud-qwen-test",
        client=cloud_router,
    )

    coordinator = ModelTierCoordinator(
        local=local_endpoint,
        cloud=cloud_endpoint,
        usage_policy=ModelUsagePolicy.AUTO,
    )
    session = coordinator.create_escalation_session()
    mcp = RecordingMCP()

    retrieval = {
        "selected": [{
            "name": "inspect_project",
            "description": "Inspect a project artifact.",
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
            },
            "inputSchema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
        }]
    }

    loop = ToolExecutionLoop(
        local,
        mcp,
        retrieval,
        escalation_session=session,
        task_id="v32d-integration-task",
    )

    result = await loop.run(
        "Inspect Character.psd and complete the remaining analysis.",
        "You are a project analysis agent.",
    )

    assert result.status == "model_completed"
    assert result.final_message == "Cloud continuation completed."

    # Local model was called twice: first MCP selection, then escalation.
    assert len(local.requests) == 2
    assert len(cloud.requests) == 1
    assert session.escalated is True

    # The MCP side effect occurred exactly once and was not replayed.
    assert mcp.calls == [
        ("inspect_project", {"path": "Character.psd"})
    ]
    assert result.tool_calls == 1
    assert result.tool_calls_succeeded == 1
    assert result.tool_calls_failed == 0

    # Cloud receives the original task, the earlier MCP call/result,
    # and the escalation control call/result in one continuous history.
    cloud_messages = cloud.requests[0].messages
    assert cloud_messages[0].role == "system"
    assert cloud_messages[1].role == "user"
    assert cloud_messages[1].content.startswith("Inspect Character.psd")

    inspection_assistant = next(
        item for item in cloud_messages
        if any(call.id == "inspect-integration-1" for call in item.tool_calls)
    )
    inspection_result = next(
        item for item in cloud_messages
        if item.role == "tool" and item.tool_call_id == "inspect-integration-1"
    )
    escalation_assistant = next(
        item for item in cloud_messages
        if any(call.id == "escalate-integration-1" for call in item.tool_calls)
    )
    escalation_result = next(
        item for item in cloud_messages
        if item.role == "tool"
        and item.tool_call_id == "escalate-integration-1"
    )

    assert inspection_assistant is not None
    assert "Character.psd" in inspection_result.content
    assert escalation_assistant is not None
    assert "accepted" in escalation_result.content

    # The internal escalation control is not offered again to cloud.
    assert MODEL_ESCALATION_TOOL_NAME not in [
        item.name for item in cloud.requests[0].tools
    ]

    # Cloud completion does not cause another local request.
    assert len(local.requests) == 2
    assert len(mcp.calls) == 1
'''

def main():
    print("V3.2-D CROSS-LAYER INTEGRATION")
    print("PROJECT:", ROOT)
    print("TARGET:", TARGET)

    if not ROOT.is_dir():
        raise RuntimeError("Project directory missing.")
    if TARGET.exists():
        raise RuntimeError(
            "Target test file already exists; refusing to overwrite."
        )

    required = [
        ROOT / "src/rigby2d_agent/model_tier_coordinator.py",
        ROOT / "src/rigby2d_agent/model_escalation_session.py",
        ROOT / "src/rigby2d_agent/tool_execution_loop.py",
    ]
    for path in required:
        if not path.is_file():
            raise RuntimeError(f"Required source missing: {path}")
        print("BASELINE", path.relative_to(ROOT), sha(path))

    ast.parse(source)
    print("NEW TEST AST: PASS")

    BACKUP.mkdir(parents=True, exist_ok=False)
    manifest = {
        "target": str(TARGET),
        "target_existed_before": False,
        "required_source_sha256": {
            str(p.relative_to(ROOT)): sha(p) for p in required
        },
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    (BACKUP / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print("BACKUP:", BACKUP)

    try:
        TARGET.write_text(source.lstrip(), encoding="utf-8")
        print("NEW TEST SHA256:", sha(TARGET))

        targeted = run([
            sys.executable, "-m", "pytest", "-q",
            "tests/test_model_escalation_integration.py",
            "tests/test_tool_execution_escalation.py",
            "tests/test_model_escalation_session.py",
        ])
        if targeted != 0:
            raise RuntimeError("Targeted pytest failed.")

        full = run([sys.executable, "-m", "pytest", "-q"])
        if full != 0:
            raise RuntimeError("Full pytest failed.")

        diff_check = run(["git", "diff", "--check"])
        if diff_check != 0:
            raise RuntimeError("git diff --check failed.")

        for path in required:
            print("FINAL SOURCE", path.relative_to(ROOT), sha(path))

        print("FINAL TEST SHA256:", sha(TARGET))
        print("BACKUP RETAINED:", BACKUP)
        print("RESULT: V3.2-D INTEGRATION TEST PASSED")
        return 0

    except Exception:
        print("\nFAILURE: rolling back only the newly created test file.")
        traceback.print_exc()
        if TARGET.exists():
            TARGET.unlink()
        print("ROLLBACK: new test file removed.")
        print("BACKUP RETAINED:", BACKUP)
        raise

try:
    with REPORT.open("w", encoding="utf-8") as stream:
        from contextlib import redirect_stdout
        with redirect_stdout(stream):
            code = main()
    print(REPORT.read_text(encoding="utf-8"))
    sys.exit(code)
except Exception:
    with REPORT.open("a", encoding="utf-8") as stream:
        traceback.print_exc(file=stream)
    print(REPORT.read_text(encoding="utf-8"))
    sys.exit(1)
