from pathlib import Path
import ast
import hashlib
import subprocess
import sys
import traceback
from datetime import datetime

ROOT = Path(r"D:\AIProjects\Rigby2D-Agent")
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
BACKUP = ROOT / "backups" / f"v32c-c1-{STAMP}"
REPORT = Path(sys.argv[1])

EXPECTED = {
    "src/rigby2d_agent/task_understanding.py":
        "8298e332772f481d5e72391ceeea06fd2bd4383b5338e64cc97acb51bf61833a",
    "src/rigby2d_agent/dynamic_planner.py":
        "5dee4cbcaa82d0285a55fddd15b05482f5845479ecf2756d8d2d4b453219e446",
    "src/rigby2d_agent/model_escalation.py":
        "59b0b878952890937ab2e228e246515587e62374b2270ded0f4ca055cc41b8c3",
}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8-sig")

def write(rel, text):
    path = ROOT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")

def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one match, got {count}")
    return text.replace(old, new, 1)

def run(cmd):
    result = subprocess.run(
        cmd, cwd=ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    return result.returncode, result.stdout

def main():
    report = []
    originals = {}
    created = []
    changed = []

    try:
        # Verify exact source versions before any write.
        for rel, expected in EXPECTED.items():
            raw = (ROOT / rel).read_bytes()
            actual = sha(raw)
            report.append(f"BASELINE {rel} {actual}")
            if actual != expected:
                raise RuntimeError(
                    f"Source changed since inspection: {rel}; {actual}"
                )

        targets = [
            "src/rigby2d_agent/task_understanding.py",
            "src/rigby2d_agent/dynamic_planner.py",
        ]
        for rel in targets:
            originals[rel] = (ROOT / rel).read_bytes()

        new_rel = "src/rigby2d_agent/model_escalation_flow.py"
        new_path = ROOT / new_rel
        if new_path.exists():
            raise RuntimeError(f"Refusing to overwrite {new_rel}")

        test_rel = "tests/test_model_escalation_flow.py"
        test_path = ROOT / test_rel
        if test_path.exists():
            raise RuntimeError(f"Refusing to overwrite {test_rel}")

        flow = '''from __future__ import annotations

import json

from .llm_client import LLMMessage, LLMRequest, LLMResponse
from .model_escalation import (
    MODEL_ESCALATION_TOOL_NAME,
    ModelEscalationRequest,
    model_escalation_tool_spec,
)


class ModelEscalationProtocolError(RuntimeError):
    """Raised when a model violates the internal escalation protocol."""


async def complete_with_model_escalation(
    llm_client,
    request: LLMRequest,
    *,
    session=None,
    phase: str,
    task_id: str | None = None,
) -> LLMResponse:
    """Complete a request with an optional task-scoped escalation session.

    Without a session this delegates to the original client unchanged.
    With a session, only the internal escalation control tool is exposed.
    The original message history is preserved across the model switch.
    """
    if session is None:
        return await llm_client.complete(request)

    if not isinstance(request, LLMRequest):
        raise TypeError("request must be an LLMRequest")

    messages = list(request.messages)
    escalation_attempted = False

    while True:
        tools = (
            ()
            if escalation_attempted or session.escalated
            else (model_escalation_tool_spec(),)
        )
        current = LLMRequest(
            messages=tuple(messages),
            tools=tools,
            temperature=request.temperature,
            max_output_tokens=request.max_output_tokens,
        )
        response = await session.complete(current)

        if not isinstance(response, LLMResponse):
            return response

        calls = response.message.tool_calls
        if not calls:
            return response

        # Fail closed: never accept an escalation mixed with any other call.
        if (
            len(calls) != 1
            or calls[0].name != MODEL_ESCALATION_TOOL_NAME
        ):
            raise ModelEscalationProtocolError(
                "Only one isolated model-escalation control call is allowed"
            )

        if escalation_attempted:
            raise ModelEscalationProtocolError(
                "Only one escalation request is allowed per phase request"
            )

        call = calls[0]
        escalation = ModelEscalationRequest.from_tool_call(call)
        accepted = session.request_escalation(
            escalation,
            phase=phase,
            task_id=task_id,
        )

        messages.append(response.message)
        messages.append(
            LLMMessage(
                role="tool",
                tool_call_id=call.id,
                content=json.dumps(
                    {
                        "status": "accepted" if accepted else "rejected",
                        "continue": True,
                    },
                    separators=(",", ":"),
                ),
            )
        )
        escalation_attempted = True
'''

        test_code = '''import asyncio
import json

import pytest

from rigby2d_agent.llm_client import (
    LLMMessage, LLMRequest, LLMResponse, ToolCall
)
from rigby2d_agent.model_escalation import MODEL_ESCALATION_TOOL_NAME
from rigby2d_agent.model_escalation_flow import (
    ModelEscalationProtocolError,
    complete_with_model_escalation,
)


def escalation_call(name=MODEL_ESCALATION_TOOL_NAME):
    return ToolCall(
        id="escalate-1",
        name=name,
        arguments={
            "reason": "reasoning_limit",
            "unresolved_problem": "Cannot resolve the constraint conflict.",
            "attempted_approaches": ["Checked dependency order."],
            "remaining_objective": "Produce a valid plan.",
            "context_summary": "The current task context.",
        },
    )


class FakeSession:
    def __init__(self, responses, accepted=True):
        self.responses = list(responses)
        self.accepted = accepted
        self.escalated = False
        self.requests = []
        self.escalation_args = []

    async def complete(self, request):
        self.requests.append(request)
        return self.responses.pop(0)

    def request_escalation(self, request, *, phase, task_id=None):
        self.escalation_args.append((request, phase, task_id))
        if self.accepted:
            self.escalated = True
        return self.accepted


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.requests = []

    async def complete(self, request):
        self.requests.append(request)
        return self.response


def response(content=None, calls=()):
    return LLMResponse(
        message=LLMMessage(
            role="assistant",
            content=content,
            tool_calls=tuple(calls),
        )
    )


def request():
    return LLMRequest(
        messages=(
            LLMMessage(role="system", content="system"),
            LLMMessage(role="user", content="original context"),
        ),
        temperature=0.1,
        max_output_tokens=100,
    )


def test_without_session_preserves_original_client_path():
    expected = response('{"ok":true}')
    client = FakeClient(expected)
    actual = asyncio.run(
        complete_with_model_escalation(
            client, request(), phase="planning"
        )
    )
    assert actual is expected
    assert len(client.requests) == 1
    assert client.requests[0].tools == ()


def test_accepted_escalation_preserves_context_and_continues():
    session = FakeSession([
        response(calls=(escalation_call(),)),
        response('{"ok":true}'),
    ])
    actual = asyncio.run(
        complete_with_model_escalation(
            object(), request(), session=session,
            phase="planning", task_id="task-1",
        )
    )
    assert actual.message.content == '{"ok":true}'
    assert len(session.requests) == 2
    assert len(session.requests[0].tools) == 1
    assert session.requests[1].tools == ()
    assert session.requests[1].messages[0].content == "system"
    assert session.requests[1].messages[1].content == "original context"
    assert session.requests[1].messages[2].tool_calls[0].id == "escalate-1"
    assert session.requests[1].messages[3].role == "tool"
    assert session.escalation_args[0][1:] == ("planning", "task-1")


def test_rejected_escalation_continues_without_reoffering_control():
    session = FakeSession([
        response(calls=(escalation_call(),)),
        response('{"ok":true}'),
    ], accepted=False)
    actual = asyncio.run(
        complete_with_model_escalation(
            object(), request(), session=session, phase="task_understanding"
        )
    )
    assert actual.message.content == '{"ok":true}'
    assert session.requests[1].tools == ()


def test_mixed_tool_call_batch_is_rejected_before_escalation():
    session = FakeSession([
        response(calls=(
            escalation_call(),
            ToolCall(
                id="ordinary-1",
                name="inspect_project",
                arguments={"path": "project"},
            ),
        ))
    ])
    with pytest.raises(ModelEscalationProtocolError, match="isolated"):
        asyncio.run(
            complete_with_model_escalation(
                object(), request(), session=session, phase="planning"
            )
        )
    assert session.escalation_args == []


def test_non_escalation_tool_call_is_rejected():
    session = FakeSession([
        response(calls=(escalation_call("inspect_project"),))
    ])
    with pytest.raises(ModelEscalationProtocolError, match="isolated"):
        asyncio.run(
            complete_with_model_escalation(
                object(), request(), session=session, phase="planning"
            )
        )
    assert session.escalation_args == []
'''

        understanding = read(targets[0])
        understanding = replace_once(
            understanding,
            "from .llm_client import LLMClient, LLMMessage, LLMRequest, LLMResponse\n",
            "from .llm_client import LLMClient, LLMMessage, LLMRequest, LLMResponse\n"
            "from .model_escalation_flow import complete_with_model_escalation\n",
            "TaskUnderstanding import",
        )
        understanding = replace_once(
            understanding,
            "    async def understand(self, task: str) -> TaskDefinition:\n",
            "    async def understand(\n"
            "        self, task: str, *, escalation_session=None,\n"
            "        task_id: str | None = None,\n"
            "    ) -> TaskDefinition:\n",
            "TaskUnderstanding signature",
        )
        understanding = replace_once(
            understanding,
            "            response = await self.llm_client.complete(request)\n",
            "            response = await complete_with_model_escalation(\n"
            "                self.llm_client, request,\n"
            "                session=escalation_session,\n"
            "                phase=\"task_understanding\",\n"
            "                task_id=task_id,\n"
            "            )\n",
            "TaskUnderstanding model call",
        )

        planner = read(targets[1])
        planner = replace_once(
            planner,
            "from .task_understanding import TaskDefinition\n",
            "from .task_understanding import TaskDefinition\n"
            "from .model_escalation_flow import complete_with_model_escalation\n",
            "DynamicPlanner import",
        )
        planner = replace_once(
            planner,
            "        is_replan: bool,\n"
            "    ) -> ExecutionPlan:\n",
            "        is_replan: bool,\n"
            "        escalation_session=None,\n"
            "        task_id: str | None = None,\n"
            "    ) -> ExecutionPlan:\n",
            "DynamicPlanner request signature",
        )
        planner = replace_once(
            planner,
            "            response = await self.llm_client.complete(request)\n",
            "            response = await complete_with_model_escalation(\n"
            "                self.llm_client, request,\n"
            "                session=escalation_session,\n"
            "                phase=\"planning\",\n"
            "                task_id=task_id,\n"
            "            )\n",
            "DynamicPlanner model call",
        )
        planner = replace_once(
            planner,
            "    async def plan(self, task: TaskDefinition) -> ExecutionPlan:\n",
            "    async def plan(\n"
            "        self, task: TaskDefinition, *, escalation_session=None,\n"
            "        task_id: str | None = None,\n"
            "    ) -> ExecutionPlan:\n",
            "DynamicPlanner plan signature",
        )
        planner = replace_once(
            planner,
            "            is_replan=False,\n"
            "        )\n",
            "            is_replan=False,\n"
            "            escalation_session=escalation_session,\n"
            "            task_id=task_id,\n"
            "        )\n",
            "DynamicPlanner plan propagation",
        )
        planner = replace_once(
            planner,
            "            current_state: Mapping[str, Any] | None = None,\n"
            "    ) -> ExecutionPlan:\n",
            "            current_state: Mapping[str, Any] | None = None,\n"
            "            escalation_session=None,\n"
            "            task_id: str | None = None,\n"
            "    ) -> ExecutionPlan:\n",
            "DynamicPlanner replan signature",
        )
        planner = replace_once(
            planner,
            "            is_replan=True,\n"
            "        )\n",
            "            is_replan=True,\n"
            "            escalation_session=escalation_session,\n"
            "            task_id=task_id,\n"
            "        )\n",
            "DynamicPlanner replan propagation",
        )

        # Validate transformed source before touching project files.
        ast.parse(flow)
        ast.parse(understanding)
        ast.parse(planner)
        ast.parse(test_code)

        BACKUP.mkdir(parents=True, exist_ok=False)
        for rel, raw in originals.items():
            target = BACKUP / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)

        # Create new files and update existing files.
        write(new_rel, flow)
        created.append(new_rel)
        write(test_rel, test_code)
        created.append(test_rel)

        for rel, content in [
            (targets[0], understanding),
            (targets[1], planner),
        ]:
            write(rel, content)
            changed.append(rel)

        # Hash and AST verification.
        for rel in [new_rel, test_rel] + targets:
            source = read(rel)
            ast.parse(source)
            report.append(f"AST PASS {rel} SHA256={sha((ROOT / rel).read_bytes())}")

        # Targeted tests then complete suite.
        rc, output = run([
            str(ROOT / ".venv" / "Scripts" / "python.exe"),
            "-m", "pytest", "-q",
            "tests/test_model_escalation_flow.py",
            "tests/test_task_understanding.py",
            "tests/test_dynamic_planner.py",
        ])
        report.append("TARGETED TESTS")
        report.append(output)
        if rc:
            raise RuntimeError("Targeted tests failed.")

        rc, output = run([
            str(ROOT / ".venv" / "Scripts" / "python.exe"),
            "-m", "pytest", "-q",
        ])
        report.append("FULL TEST SUITE")
        report.append(output)
        if rc:
            raise RuntimeError("Full test suite failed.")

        rc, output = run(["git", "diff", "--check"])
        report.append("GIT DIFF CHECK")
        report.append(output)
        if rc:
            raise RuntimeError("git diff --check failed.")

        report.append("RESULT: SUCCESS")
        report.append(f"BACKUP: {BACKUP}")
        report.append("No staging, commit, reset, or cleanup performed.")
        REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
        print("\n".join(report))
        return 0

    except Exception:
        report.append("RESULT: FAILURE; rolling back this patch.")
        report.append(traceback.format_exc())

        for rel in reversed(changed):
            backup = BACKUP / rel
            if backup.exists():
                (ROOT / rel).write_bytes(backup.read_bytes())

        for rel in reversed(created):
            path = ROOT / rel
            if path.exists():
                path.unlink()

        report.append("ROLLBACK: completed for this patch.")
        REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
        print("\n".join(report))
        return 1

if __name__ == "__main__":
    raise SystemExit(main())