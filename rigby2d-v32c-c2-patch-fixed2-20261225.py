from pathlib import Path
import ast
import hashlib
import subprocess
import sys
import traceback
from datetime import datetime

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
BACKUP = ROOT / "backups" / (
    "v32c-c2-" + datetime.now().strftime("%Y%m%d-%H%M%S")
)
REPORT = Path(sys.argv[1])

SOURCE = "src/rigby2d_agent/tool_execution_loop.py"
TEST = "tests/test_tool_execution_escalation.py"

EXPECTED_SOURCE = "4aa52c192a6f38d4cb3d582bf23372849a7cbf47d26edb4b8ca8e339b69133cc"

def sha(data):
    return hashlib.sha256(data).hexdigest()

def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected 1 match, got {count}")
    return text.replace(old, new, 1)

def run(args):
    p = subprocess.run(
        args, cwd=ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    return p.returncode, p.stdout

def main():
    log = []
    original = None
    changed = False
    created = False

    try:
        source_path = ROOT / SOURCE
        test_path = ROOT / TEST

        original = source_path.read_bytes()
        actual = sha(original)
        log.append(f"SOURCE SHA256: {actual}")
        if actual != EXPECTED_SOURCE:
            raise RuntimeError("ToolExecutionLoop changed since inspection.")

        if test_path.exists():
            raise RuntimeError(f"Refusing to overwrite {TEST}")

        source = original.decode("utf-8-sig")
        tree = ast.parse(source)

        # Add imports after the existing module import block.
        import_nodes = [
            n for n in tree.body
            if isinstance(n, (ast.Import, ast.ImportFrom))
        ]
        if not import_nodes:
            raise RuntimeError("Could not locate module imports.")

        lines = source.splitlines(keepends=True)
        last_import_line = max(n.end_lineno for n in import_nodes)
        lines.insert(
            last_import_line,
            "from .model_escalation import ("
            "MODEL_ESCALATION_TOOL_NAME, ModelEscalationRequest, "
            "model_escalation_tool_spec)\n"
            "from .model_escalation_session import ModelEscalationSession\n"
        )
        source = "".join(lines)

        # Constructor: add optional task-scoped session parameters.
        source = replace_once(
            source,
            "        event_callback: Callable[..., Any] | None = None,\n"
            "    ):",
            "        event_callback: Callable[..., Any] | None = None,\n"
            "        escalation_session: ModelEscalationSession | None = None,\n"
            "        task_id: str | None = None,\n"
            "    ):",
            "constructor signature",
        )

        source = replace_once(
            source,
            "        self.event_callback = event_callback\n",
            "        self.event_callback = event_callback\n"
            "        if escalation_session is not None and not (callable(getattr(escalation_session, 'complete', None)) and callable(getattr(escalation_session, 'request_escalation', None)) and isinstance(getattr(escalation_session, 'escalated', None), bool)):\n"
            ""
            "            raise TypeError("
            "'escalation_session must be a ModelEscalationSession or None.')\n"
            "        if task_id is not None and ("
            "not isinstance(task_id, str) or not task_id.strip()):\n"
            "            raise ValueError('task_id must be a non-empty string or None.')\n"
            "        self.escalation_session = escalation_session\n"
            "        self.task_id = task_id\n",
            "constructor session assignment",
        )

        # Track whether this execution loop already offered escalation.
        source = replace_once(
            source,
            "        failed_fingerprints = set()\n",
            "        failed_fingerprints = set()\n"
            "        escalation_attempted = False\n",
            "run escalation state",
        )

        # Include the private control tool only when a session can use it.
        source = replace_once(
            source,
            "            request = LLMRequest(\n"
            "                messages=tuple(messages),\n"
            "                tools=self.tools,\n",
            "            request_tools = self.tools\n"
            "            if (self.escalation_session is not None\n"
            "                    and not escalation_attempted\n"
            "                    and not self.escalation_session.escalated):\n"
            "                request_tools = self.tools + (model_escalation_tool_spec(),)\n"
            "            request = LLMRequest(\n"
            "                messages=tuple(messages),\n"
            "                tools=request_tools,\n",
            "request tool definitions",
        )

        # Use the task-scoped session when present; preserve old path otherwise.
        source = replace_once(
            source,
            "            response = await self.llm_client.complete(request)\n",
            "            if self.escalation_session is None:\n"
            "                response = await self.llm_client.complete(request)\n"
            "            else:\n"
            "                response = await self.escalation_session.complete(request)\n",
            "model completion call",
        )

        # Process an isolated internal escalation before entering the MCP loop.
        anchor = (
            "            seen_ids.update(current_ids)\n"
            "\n"
            "            for index, tool_call in enumerate(tool_calls):\n"
        )
        replacement = (
            "            seen_ids.update(current_ids)\n"
            "\n"
            "            escalation_calls = [\n"
            "                item for item in tool_calls\n"
            "                if item.name == MODEL_ESCALATION_TOOL_NAME\n"
            "            ]\n"
            "            if escalation_calls:\n"
            "                if self.escalation_session is None:\n"
            "                    raise ToolExecutionError(\n"
            "                        'Model escalation is unavailable without a task session.'\n"
            "                    )\n"
            "                if len(tool_calls) != 1:\n"
            "                    raise ToolExecutionError(\n"
            "                        'Escalation must be the only call in its response batch.'\n"
            "                    )\n"
            "                if escalation_attempted:\n"
            "                    raise ToolExecutionError(\n"
            "                        'Only one escalation request is allowed per execution loop.'\n"
            "                    )\n"
            "                escalation_call = escalation_calls[0]\n"
            "                try:\n"
            "                    escalation_request = ModelEscalationRequest.from_tool_call(\n"
            "                        escalation_call\n"
            "                    )\n"
            "                    accepted = self.escalation_session.request_escalation(\n"
            "                        escalation_request,\n"
            "                        phase='execution',\n"
            "                        task_id=self.task_id,\n"
            "                    )\n"
            "                except Exception as exc:\n"
            "                    raise ToolExecutionError(\n"
            "                        f'Invalid model escalation request: {type(exc).__name__}: {exc}'\n"
            "                    ) from exc\n"
            "                messages.append(\n"
            "                    self._tool_message(\n"
            "                        escalation_call,\n"
            "                        {\n"
            "                            'ok': bool(accepted),\n"
            "                            'status': 'accepted' if accepted else 'rejected',\n"
            "                            'continue': True,\n"
            "                        },\n"
            "                    )\n"
            "                )\n"
            "                escalation_attempted = True\n"
            "                continue\n"
            "\n"
            "            for index, tool_call in enumerate(tool_calls):\n"
        )
        source = replace_once(
            source, anchor, replacement, "escalation dispatch insertion"
        )

        # Ensure the transformed source is syntactically valid.
        ast.parse(source)

        test_code = r'''import pytest

from rigby2d_agent.llm_client import LLMMessage, LLMResponse, ToolCall
from rigby2d_agent.model_escalation import MODEL_ESCALATION_TOOL_NAME
from rigby2d_agent.tool_execution_loop import ToolExecutionError, ToolExecutionLoop


READ_ONLY = {"readOnlyHint": True, "destructiveHint": False}


def retrieval():
    return {
        "selected": [{
            "name": "inspect_project",
            "description": "Inspect project.",
            "annotations": READ_ONLY,
            "inputSchema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
        }]
    }


def tool_call(call_id="call-1"):
    return ToolCall(
        id=call_id,
        name="inspect_project",
        arguments={"path": "Character.psd"},
    )


def escalation_call():
    return ToolCall(
        id="escalate-1",
        name=MODEL_ESCALATION_TOOL_NAME,
        arguments={
            "reason": "reasoning_limit",
            "unresolved_problem": "Cannot resolve the current constraint.",
            "attempted_approaches": ["Checked the dependency order."],
            "remaining_objective": "Complete the task.",
            "context_summary": "Existing task and tool context.",
        },
    )


def assistant_tool(*calls):
    return LLMResponse(
        message=LLMMessage(role="assistant", tool_calls=tuple(calls)),
        finish_reason="tool_calls",
    )


def assistant_final(content="Completed"):
    return LLMResponse(
        message=LLMMessage(role="assistant", content=content),
        finish_reason="stop",
    )


class FakeSession:
    def __init__(self, responses, accepted=True):
        self.responses = list(responses)
        self.accepted = accepted
        self.escalated = False
        self.requests = []
        self.escalation_events = []

    async def complete(self, request):
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("Unexpected model request")
        return self.responses.pop(0)

    def request_escalation(self, request, *, phase, task_id=None):
        self.escalation_events.append((request, phase, task_id))
        if self.accepted:
            self.escalated = True
        return self.accepted


class FakeLLM:
    async def complete(self, request):
        raise AssertionError("Session should handle model completion")


class FakeMCP:
    def __init__(self):
        self.calls = []

    def get_tool(self, name):
        return {"name": name, "annotations": READ_ONLY}

    async def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return {
            "tool": name,
            "isError": False,
            "content": [],
            "structuredContent": {"ok": True},
        }


@pytest.mark.asyncio
async def test_accepted_escalation_continues_without_counting_as_mcp():
    session = FakeSession([
        assistant_tool(escalation_call()),
        assistant_final("Cloud continuation completed."),
    ])
    mcp = FakeMCP()
    loop = ToolExecutionLoop(
        FakeLLM(), mcp, retrieval(),
        escalation_session=session, task_id="task-42",
    )

    result = await loop.run("Inspect project.", "Expert.")

    assert result.status == "model_completed"
    assert result.rounds == 2
    assert result.tool_calls == 0
    assert result.tool_calls_succeeded == 0
    assert result.tool_calls_failed == 0
    assert mcp.calls == []
    assert session.escalated is True
    assert session.escalation_events[0][1:] == ("execution", "task-42")
    assert MODEL_ESCALATION_TOOL_NAME in [
        item.name for item in session.requests[0].tools
    ]
    assert MODEL_ESCALATION_TOOL_NAME not in [
        item.name for item in session.requests[1].tools
    ]
    assert session.requests[1].messages[0].content == "Expert."
    assert session.requests[1].messages[2].tool_calls[0].id == "escalate-1"
    assert session.requests[1].messages[3].role == "tool"


@pytest.mark.asyncio
async def test_rejected_escalation_does_not_offer_control_again():
    session = FakeSession([
        assistant_tool(escalation_call()),
        assistant_final("Local continuation completed."),
    ], accepted=False)
    loop = ToolExecutionLoop(
        FakeLLM(), FakeMCP(), retrieval(),
        escalation_session=session,
    )

    result = await loop.run("Inspect.", "Expert.")

    assert result.status == "model_completed"
    assert session.escalated is False
    assert MODEL_ESCALATION_TOOL_NAME in [
        item.name for item in session.requests[0].tools
    ]
    assert MODEL_ESCALATION_TOOL_NAME not in [
        item.name for item in session.requests[1].tools
    ]


@pytest.mark.asyncio
async def test_mixed_escalation_and_mcp_batch_is_rejected_before_side_effects():
    session = FakeSession([
        assistant_tool(escalation_call(), tool_call()),
    ])
    mcp = FakeMCP()
    loop = ToolExecutionLoop(
        FakeLLM(), mcp, retrieval(),
        escalation_session=session,
    )

    with pytest.raises(ToolExecutionError, match="only call"):
        await loop.run("Inspect.", "Expert.")

    assert mcp.calls == []
    assert session.escalation_events == []


@pytest.mark.asyncio
async def test_normal_mcp_execution_still_works_with_session():
    session = FakeSession([
        assistant_tool(tool_call()),
        assistant_final("Inspection completed."),
    ])
    mcp = FakeMCP()
    loop = ToolExecutionLoop(
        FakeLLM(), mcp, retrieval(),
        escalation_session=session,
    )

    result = await loop.run("Inspect.", "Expert.")

    assert result.status == "model_completed"
    assert result.tool_calls == 1
    assert result.tool_calls_succeeded == 1
    assert len(mcp.calls) == 1
    assert session.escalation_events == []
    assert len(session.requests[1].messages) == 4
    assert session.requests[1].messages[-1].role == "tool"
'''

        ast.parse(test_code)

        # Create backup before the first project write.
        BACKUP.mkdir(parents=True, exist_ok=False)
        backup_file = BACKUP / SOURCE
        backup_file.parent.mkdir(parents=True, exist_ok=True)
        backup_file.write_bytes(original)

        # Mark changed before writing, so rollback also covers partial writes.
        changed = True
        source_path.write_text(source, encoding="utf-8", newline="\n")

        created = True
        test_path.write_text(test_code, encoding="utf-8", newline="\n")

        for rel in (SOURCE, TEST):
            path = ROOT / rel
            text = path.read_text(encoding="utf-8-sig")
            ast.parse(text)
            log.append(f"AST PASS {rel} SHA256={sha(path.read_bytes())}")

        python = str(ROOT / ".venv" / "Scripts" / "python.exe")

        rc, output = run([
            python, "-m", "pytest", "-q",
            TEST,
            "tests/test_tool_execution_loop.py",
        ])
        log.extend(["TARGETED TESTS", output])
        if rc:
            raise RuntimeError("Targeted tests failed.")

        rc, output = run([python, "-m", "pytest", "-q"])
        log.extend(["FULL TEST SUITE", output])
        if rc:
            raise RuntimeError("Full test suite failed.")

        rc, output = run(["git", "diff", "--check"])
        log.extend(["GIT DIFF CHECK", output])
        if rc:
            raise RuntimeError("git diff --check failed.")

        log.extend([
            "RESULT: SUCCESS",
            f"BACKUP: {BACKUP}",
            "No staging, commit, reset, or cleanup performed.",
        ])
        REPORT.write_text("\n".join(log) + "\n", encoding="utf-8")
        print("\n".join(log))
        return 0

    except Exception:
        log.append("RESULT: FAILURE; rolling back this patch.")
        log.append(traceback.format_exc())

        if changed and original is not None:
            (ROOT / SOURCE).write_bytes(original)

        if created:
            path = ROOT / TEST
            if path.exists():
                path.unlink()

        log.append("ROLLBACK: completed for this patch.")
        REPORT.write_text("\n".join(log) + "\n", encoding="utf-8")
        print("\n".join(log))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
