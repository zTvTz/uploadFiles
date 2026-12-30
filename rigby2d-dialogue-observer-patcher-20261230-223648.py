from pathlib import Path
import hashlib
import json
import py_compile
import shutil
import subprocess
import sys
import traceback

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(sys.argv[1])
BACKUP = PROJECT / "backups" / "dialogue-observer-baseline-20261230-215544"

EXPECTED = {
    "src/rigby2d_agent/model_tier_coordinator.py": "650B1BF07A001CDA9F543EF146B598F61C7ABB51A48B90597357974501480D5A",
    "src/rigby2d_agent/model_runtime_config.py": "55191A49C5DE494E48B49242A8633C6A32D97C0E2917B2DCD0F7C74091D994A2",
    "src/rigby2d_agent/tool_execution_loop.py": "3D9EB7C20F87E6DD819C64B9B7F087476B2700BFA1050758977CCFB5B199AE21",
    "src/rigby2d_agent/llm_client.py": "A7D7380081FB714EAAD77FB864A952AF157C76FBC93C4DA7B55C504CF75B9EE3",
    "src/rigby2d_agent/dynamic_planner.py": "66E95950A19A7B8F4F740326E542D30CA228344DDBA524768DABDAAAB4E9706B",
    "src/rigby2d_agent/task_understanding.py": "4AEF746E1F18ADC350F892D4B5E3A8BC77B7A3B552B92792E45AA2301972A198",
    "src/rigby2d_agent/model_escalation_flow.py": "EB443E8AD3CE2877E68371E87BD733049979E1675FC0F126178E775BF6A19982",
}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected one exact anchor, found {count}")
    return source.replace(old, new, 1)

def insert_before(source, anchor, addition, label):
    return replace_once(source, anchor, addition + anchor, label)

def main():
    report = []
    staged = {}
    originals = {}
    written = []

    def log(value):
        report.append(str(value))

    try:
        log("PHASE=PRECHECK")
        if not BACKUP.is_dir():
            raise RuntimeError("Baseline backup directory missing.")

        for relative, expected_hash in EXPECTED.items():
            path = PROJECT / relative
            if not path.is_file():
                raise RuntimeError(f"Source missing: {relative}")
            actual = sha(path)
            if actual != expected_hash:
                raise RuntimeError(
                    f"Source hash mismatch: {relative}; expected={expected_hash}; actual={actual}"
                )

            candidates = list(BACKUP.rglob(Path(relative).name))
            valid_backup = [
                item for item in candidates
                if item.is_file() and sha(item) == expected_hash
            ]
            if len(valid_backup) != 1:
                raise RuntimeError(
                    f"Verified backup mismatch for {relative}: "
                    f"matching backups={len(valid_backup)}"
                )
            originals[relative] = path.read_bytes()
            log(f"PRECHECK_OK={relative}")

        new_module = PROJECT / "src/rigby2d_agent/dialogue_observer.py"
        if new_module.exists():
            raise RuntimeError("dialogue_observer.py already exists; refusing overwrite.")

        new_test = PROJECT / "tests/test_dialogue_observer.py"
        if new_test.exists():
            raise RuntimeError("test_dialogue_observer.py already exists; refusing overwrite.")

        log("PHASE=STAGE")

        # New independent observer module.
        observer_source = r'''"""Opt-in, privacy-conscious model and tool dialogue observer."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_SECRET_KEY = re.compile(
    r"(?:api.?key|access.?token|refresh.?token|authorization|password|passwd|"
    r"secret|credential|private.?key)",
    re.IGNORECASE,
)
_SECRET_TEXT = re.compile(
    r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]+"
    r"|((?:api[_-]?key|access[_-]?token|password|secret|authorization)"
    r"\s*[:=]\s*)[^\s,;]+"
)
_HIDDEN_BLOCK = re.compile(
    r"<(think|analysis|reasoning)\b[^>]*>.*?</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_MAX_TEXT = 12000


def _clean_text(value: str) -> str:
    value = _HIDDEN_BLOCK.sub("[hidden reasoning omitted]", value)
    value = _SECRET_TEXT.sub(
        lambda match: (
            (match.group(1) or match.group(2) or "") + "[REDACTED]"
        ),
        value,
    )
    if len(value) > _MAX_TEXT:
        value = value[:_MAX_TEXT] + "\n[truncated]"
    return value


def _clean(value: Any, key: str = "") -> Any:
    if key and _SECRET_KEY.search(key):
        return "[REDACTED]"
    if isinstance(value, str):
        return _clean_text(value)
    if isinstance(value, dict):
        return {
            str(item_key): _clean(item_value, str(item_key))
            for item_key, item_value in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _clean_text(str(value))


def _message_dict(message) -> dict[str, Any]:
    calls = []
    for call in getattr(message, "tool_calls", ()) or ():
        calls.append({
            "id": getattr(call, "id", None),
            "name": getattr(call, "name", None),
            "arguments": _clean(dict(getattr(call, "arguments", {}) or {})),
        })
    return {
        "role": getattr(message, "role", "unknown"),
        "name": getattr(message, "name", None),
        "tool_call_id": getattr(message, "tool_call_id", None),
        "content": _clean_text(getattr(message, "content", None) or ""),
        "tool_calls": calls,
    }


class DialogueObserver:
    """Append structured dialogue records and optionally print them."""

    def __init__(self, *, log_path: str | None = None, console: bool = False):
        if log_path is not None and (
            not isinstance(log_path, str) or not log_path.strip()
        ):
            raise ValueError("log_path must be a non-empty string or None")
        if not isinstance(console, bool):
            raise TypeError("console must be bool")
        self._path = Path(log_path).expanduser() if log_path else None
        self._console = console
        self._lock = threading.Lock()

    @staticmethod
    def _base(event: str, **fields) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            **_clean(fields),
        }

    def _write(self, payload: dict[str, Any]) -> None:
        try:
            line = json.dumps(
                payload, ensure_ascii=False, separators=(",", ":"), default=str
            )
            with self._lock:
                if self._path is not None:
                    self._path.parent.mkdir(parents=True, exist_ok=True)
                    with self._path.open("a", encoding="utf-8") as stream:
                        stream.write(line + "\n")
                if self._console:
                    print("[RIGBY DIALOGUE] " + line, flush=True)
        except Exception:
            # Observability must never change task execution.
            return

    def record_model_request(
        self, *, request_id, phase, task_id, tier, provider, model_id,
        fallback_reason, request
    ) -> None:
        messages = [
            _message_dict(message)
            for message in getattr(request, "messages", ())
            if getattr(message, "role", None) != "system"
        ]
        tools = [
            {
                "name": getattr(tool, "name", None),
                "description": _clean_text(
                    getattr(tool, "description", "") or ""
                ),
            }
            for tool in getattr(request, "tools", ())
        ]
        self._write(self._base(
            "model_request",
            request_id=request_id,
            phase=phase,
            task_id=task_id,
            tier=tier,
            provider=provider,
            model_id=model_id,
            fallback_reason=fallback_reason,
            messages=messages,
            tools=tools,
        ))

    def record_model_response(
        self, *, request_id, phase, task_id, tier, provider, model_id,
        duration_ms, response
    ) -> None:
        message = getattr(response, "message", None)
        usage_obj = getattr(response, "usage", None)
        usage = None
        if usage_obj is not None:
            usage = {
                name: getattr(usage_obj, name, None)
                for name in ("prompt_tokens", "completion_tokens", "total_tokens")
            }
        self._write(self._base(
            "model_response",
            request_id=request_id,
            phase=phase,
            task_id=task_id,
            tier=tier,
            provider=provider,
            model_id=model_id,
            duration_ms=duration_ms,
            finish_reason=getattr(response, "finish_reason", None),
            usage=usage,
            message=_message_dict(message) if message is not None else None,
        ))

    def record_model_error(
        self, *, request_id, phase, task_id, tier, provider, model_id,
        duration_ms, error
    ) -> None:
        self._write(self._base(
            "model_error",
            request_id=request_id,
            phase=phase,
            task_id=task_id,
            tier=tier,
            provider=provider,
            model_id=model_id,
            duration_ms=duration_ms,
            error_type=type(error).__name__,
            error=_clean_text(str(error)),
        ))

    def record_tool_event(self, *, event, task_id, tool_call, payload=None) -> None:
        self._write(self._base(
            "tool_" + str(event),
            task_id=task_id,
            tool_call_id=getattr(tool_call, "id", None),
            tool_name=getattr(tool_call, "name", None),
            arguments=_clean(dict(getattr(tool_call, "arguments", {}) or {})),
            payload=_clean(payload) if payload is not None else None,
        ))
'''
        staged["src/rigby2d_agent/dialogue_observer.py"] = observer_source

        # LLM request metadata.
        relative = "src/rigby2d_agent/llm_client.py"
        source = originals[relative].decode("utf-8-sig")
        source = replace_once(
            source,
            '    response_format: Mapping[str, Any] | None = None\n',
            '    response_format: Mapping[str, Any] | None = None\n'
            '    phase: str | None = None\n'
            '    task_id: str | None = None\n',
            "LLMRequest metadata fields",
        )
        staged[relative] = source

        # Central model endpoint instrumentation.
        relative = "src/rigby2d_agent/model_tier_coordinator.py"
        source = originals[relative].decode("utf-8-sig")
        source = replace_once(
            source,
            "import threading\n",
            "import threading\nimport time\n",
            "coordinator time import",
        )
        source = replace_once(
            source,
            "        event_callback: EventCallback | None = None,\n"
            "        usage_policy: ModelUsagePolicy = ModelUsagePolicy.AUTO,\n",
            "        event_callback: EventCallback | None = None,\n"
            "        usage_policy: ModelUsagePolicy = ModelUsagePolicy.AUTO,\n"
            "        dialogue_observer=None,\n",
            "coordinator constructor",
        )
        source = replace_once(
            source,
            "        self._event_callback = event_callback\n",
            "        self._event_callback = event_callback\n"
            "        if dialogue_observer is not None and not callable(\n"
            "            getattr(dialogue_observer, 'record_model_request', None)\n"
            "        ):\n"
            "            raise TypeError('dialogue_observer must provide record_model_request().')\n"
            "        self._dialogue_observer = dialogue_observer\n",
            "coordinator observer assignment",
        )
        source = insert_before(
            source,
            "    async def _call_cloud(\n",
            "    @property\n"
            "    def dialogue_observer(self):\n"
            "        return self._dialogue_observer\n"
            "\n"
            "    def _observe_dialogue(self, method: str, **kwargs) -> None:\n"
            "        observer = self._dialogue_observer\n"
            "        callback = getattr(observer, method, None) if observer is not None else None\n"
            "        if not callable(callback):\n"
            "            return\n"
            "        try:\n"
            "            callback(**kwargs)\n"
            "        except Exception:\n"
            "            pass\n"
            "\n"
            "    async def _invoke_endpoint(\n"
            "        self, endpoint, request: LLMRequest, *, request_id: str,\n"
            "        fallback_reason: str | None,\n"
            "    ) -> LLMResponse:\n"
            "        started = time.monotonic()\n"
            "        metadata = {\n"
            "            'request_id': request_id,\n"
            "            'phase': request.phase or 'unspecified',\n"
            "            'task_id': request.task_id,\n"
            "            'tier': endpoint.tier.value,\n"
            "            'provider': endpoint.provider,\n"
            "            'model_id': endpoint.model_id,\n"
            "        }\n"
            "        self._observe_dialogue(\n"
            "            'record_model_request', **metadata,\n"
            "            fallback_reason=fallback_reason, request=request,\n"
            "        )\n"
            "        try:\n"
            "            response = await endpoint.client.complete(request)\n"
            "            if not isinstance(response, LLMResponse):\n"
            "                raise TypeError('Model endpoint returned a non-LLMResponse value.')\n"
            "        except Exception as exc:\n"
            "            self._observe_dialogue(\n"
            "                'record_model_error', **metadata,\n"
            "                duration_ms=round((time.monotonic() - started) * 1000),\n"
            "                error=exc,\n"
            "            )\n"
            "            raise\n"
            "        self._observe_dialogue(\n"
            "            'record_model_response', **metadata,\n"
            "            duration_ms=round((time.monotonic() - started) * 1000),\n"
            "            response=response,\n"
            "        )\n"
            "        return response\n"
            "\n",
            "insert endpoint observer",
        )
        source = replace_once(
            source,
            "            response = await endpoint.client.complete(request)\n",
            "            response = await self._invoke_endpoint(\n"
            "                endpoint, request, request_id=request_id,\n"
            "                fallback_reason=fallback_reason,\n"
            "            )\n",
            "cloud endpoint call",
        )
        source = replace_once(
            source,
            "            response = await local.client.complete(request)\n",
            "            response = await self._invoke_endpoint(\n"
            "                local, request, request_id=request_id,\n"
            "                fallback_reason=None,\n"
            "            )\n",
            "local endpoint call",
        )
        staged[relative] = source

        # Runtime environment configuration.
        relative = "src/rigby2d_agent/model_runtime_config.py"
        source = originals[relative].decode("utf-8-sig")
        source = replace_once(
            source,
            "from rigby2d_agent.model_audit import JsonlModelAuditSink\n",
            "from rigby2d_agent.model_audit import JsonlModelAuditSink\n"
            "from rigby2d_agent.dialogue_observer import DialogueObserver\n",
            "runtime observer import",
        )
        source = replace_once(
            source,
            "    combined_callback = _combine_event_callbacks(\n"
            "        audit_sink,\n"
            "        event_callback,\n"
            "    )\n\n"
            "    return ModelTierCoordinator(\n",
            "    combined_callback = _combine_event_callbacks(\n"
            "        audit_sink,\n"
            "        event_callback,\n"
            "    )\n"
            "    dialogue_log_path = environment.get('RIGBY_DIALOGUE_LOG_PATH')\n"
            "    if dialogue_log_path is not None:\n"
            "        if not isinstance(dialogue_log_path, str) or not dialogue_log_path.strip():\n"
            "            raise ModelRuntimeConfigurationError(\n"
            "                'RIGBY_DIALOGUE_LOG_PATH must be a non-empty path.'\n"
            "            )\n"
            "        dialogue_log_path = dialogue_log_path.strip()\n"
            "    dialogue_console = _parse_bool(\n"
            "        environment.get('RIGBY_DIALOGUE_CONSOLE', 'false'),\n"
            "        'RIGBY_DIALOGUE_CONSOLE',\n"
            "    )\n"
            "    dialogue_observer = (\n"
            "        DialogueObserver(log_path=dialogue_log_path, console=dialogue_console)\n"
            "        if dialogue_log_path is not None or dialogue_console\n"
            "        else None\n"
            "    )\n\n"
            "    return ModelTierCoordinator(\n",
            "runtime observer configuration",
        )
        source = replace_once(
            source,
            "        event_callback=combined_callback,\n"
            "        usage_policy=config.usage_policy,\n",
            "        event_callback=combined_callback,\n"
            "        usage_policy=config.usage_policy,\n"
            "        dialogue_observer=dialogue_observer,\n",
            "runtime coordinator observer",
        )
        staged[relative] = source

        # Add phase/task metadata at the three model request sites.
        relative = "src/rigby2d_agent/task_understanding.py"
        source = originals[relative].decode("utf-8-sig")
        source = replace_once(
            source,
            "            response_format={\"type\": \"json_object\"},\n",
            "            response_format={\"type\": \"json_object\"},\n"
            "            phase='task_understanding',\n"
            "            task_id=task_id,\n",
            "task understanding request metadata",
        )
        staged[relative] = source

        relative = "src/rigby2d_agent/dynamic_planner.py"
        source = originals[relative].decode("utf-8-sig")
        source = replace_once(
            source,
            "            max_output_tokens=self.max_output_tokens,\n"
            "        )\n\n"
            "        try:\n"
            "            response = await complete_with_model_escalation(\n",
            "            max_output_tokens=self.max_output_tokens,\n"
            "            phase='planning',\n"
            "            task_id=task_id,\n"
            "        )\n\n"
            "        try:\n"
            "            response = await complete_with_model_escalation(\n",
            "planner request metadata",
        )
        staged[relative] = source

        relative = "src/rigby2d_agent/tool_execution_loop.py"
        source = originals[relative].decode("utf-8-sig")
        source = insert_before(
            source,
            "    async def _emit_event(self, event: str, tool_call) -> None:\n",
            "    def _record_dialogue_tool(self, event, tool_call, payload=None):\n"
            "        target = self.llm_client\n"
            "        if self.escalation_session is not None:\n"
            "            target = getattr(self.escalation_session, '_coordinator', target)\n"
            "        observer = getattr(target, 'dialogue_observer', None)\n"
            "        callback = getattr(observer, 'record_tool_event', None)\n"
            "        if not callable(callback):\n"
            "            return\n"
            "        try:\n"
            "            callback(\n"
            "                event=event, task_id=self.task_id,\n"
            "                tool_call=tool_call, payload=payload,\n"
            "            )\n"
            "        except Exception:\n"
            "            pass\n"
            "\n",
            "tool observer helper",
        )
        source = replace_once(
            source,
            "    async def _emit_event(self, event: str, tool_call) -> None:\n"
            "        if self.event_callback is None:\n",
            "    async def _emit_event(self, event: str, tool_call) -> None:\n"
            "        self._record_dialogue_tool(event, tool_call)\n"
            "        if self.event_callback is None:\n",
            "tool event observer",
        )
        source = replace_once(
            source,
            "                max_output_tokens=self.max_output_tokens,\n"
            "            )\n\n"
            "            if self.escalation_session is None:\n",
            "                max_output_tokens=self.max_output_tokens,\n"
            "                phase='execution',\n"
            "                task_id=self.task_id,\n"
            "            )\n\n"
            "            if self.escalation_session is None:\n",
            "execution request metadata",
        )
        source = replace_once(
            source,
            "                    payload = {\n"
            "                        \"ok\": True,\n"
            "                        \"result\": result,\n"
            "                    }\n\n"
            "                    messages.append(\n",
            "                    payload = {\n"
            "                        \"ok\": True,\n"
            "                        \"result\": result,\n"
            "                    }\n"
            "                    self._record_dialogue_tool('result', tool_call, payload)\n\n"
            "                    messages.append(\n",
            "tool result observer",
        )
        staged[relative] = source

        # Preserve metadata when the escalation flow clones a request.
        relative = "src/rigby2d_agent/model_escalation_flow.py"
        source = originals[relative].decode("utf-8-sig")
        source = replace_once(
            source,
            "            response_format=request.response_format,\n",
            "            response_format=request.response_format,\n"
            "            phase=request.phase,\n"
            "            task_id=request.task_id,\n",
            "escalation request metadata propagation",
        )
        staged[relative] = source

        # Standalone observer tests.
        test_source = r'''import json

from rigby2d_agent.dialogue_observer import DialogueObserver
from rigby2d_agent.llm_client import LLMMessage, LLMRequest, LLMResponse, ToolCall


def test_model_dialogue_is_written_without_system_prompt(tmp_path):
    log = tmp_path / "dialogue.jsonl"
    observer = DialogueObserver(log_path=str(log))

    request = LLMRequest(
        messages=(
            LLMMessage(role="system", content="internal system prompt"),
            LLMMessage(role="user", content="Please inspect this project."),
        ),
        phase="task_understanding",
        task_id="task-1",
    )
    observer.record_model_request(
        request_id="req-1",
        phase=request.phase,
        task_id=request.task_id,
        tier="local",
        provider="llama.cpp",
        model_id="test-model",
        fallback_reason=None,
        request=request,
    )

    response = LLMResponse(
        message=LLMMessage(
            role="assistant",
            content="I will inspect the project. <think>private reasoning</think>Done.",
        ),
        finish_reason="stop",
    )
    observer.record_model_response(
        request_id="req-1",
        phase="task_understanding",
        task_id="task-1",
        tier="local",
        provider="llama.cpp",
        model_id="test-model",
        duration_ms=123,
        response=response,
    )

    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [item["event"] for item in records] == ["model_request", "model_response"]
    assert "internal system prompt" not in log.read_text(encoding="utf-8")
    assert records[0]["messages"][0]["content"] == "Please inspect this project."
    assert "[hidden reasoning omitted]" in records[1]["message"]["content"]
    assert "private reasoning" not in log.read_text(encoding="utf-8")


def test_tool_event_redacts_secret_fields(tmp_path):
    log = tmp_path / "tools.jsonl"
    observer = DialogueObserver(log_path=str(log))
    call = ToolCall(
        id="call-1",
        name="inspect_project",
        arguments={"path": "D:/project", "api_key": "do-not-log"},
    )
    observer.record_tool_event(
        event="started",
        task_id="task-2",
        tool_call=call,
    )
    record = json.loads(log.read_text(encoding="utf-8").strip())
    assert record["event"] == "tool_started"
    assert record["arguments"]["api_key"] == "[REDACTED]"
    assert "do-not-log" not in log.read_text(encoding="utf-8")


def test_observer_write_failure_does_not_raise(tmp_path):
    invalid_target = tmp_path / "a-file"
    invalid_target.write_text("occupied", encoding="utf-8")
    observer = DialogueObserver(log_path=str(invalid_target / "child.jsonl"))
    observer.record_tool_event(
        event="failed",
        task_id=None,
        tool_call=ToolCall(id="call-2", name="test", arguments={}),
        payload={"ok": False},
    )
'''
        staged["tests/test_dialogue_observer.py"] = test_source

        log("STAGE_OK=" + ",".join(staged.keys()))

        # Compile staged Python before touching source files.
        import tempfile
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            for relative, content in staged.items():
                candidate = temp_root / Path(relative).name
                candidate.write_text(content, encoding="utf-8")
                py_compile.compile(str(candidate), doraise=True)
        log("STAGED_COMPILE=PASS")

        # Recheck every source immediately before writing.
        for relative, expected_hash in EXPECTED.items():
            if sha(PROJECT / relative) != expected_hash:
                raise RuntimeError(f"Source changed during staging: {relative}")

        log("PHASE=WRITE")
        try:
            for relative, content in staged.items():
                target = PROJECT / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    raise RuntimeError(f"Refusing to overwrite: {relative}")
                target.write_text(content, encoding="utf-8", newline="\n")
                written.append(target)
                log(f"WRITTEN={relative}")

            for relative in EXPECTED:
                target = PROJECT / relative
                py_compile.compile(str(target), doraise=True)
            py_compile.compile(
                str(PROJECT / "src/rigby2d_agent/dialogue_observer.py"),
                doraise=True,
            )
            py_compile.compile(
                str(PROJECT / "tests/test_dialogue_observer.py"),
                doraise=True,
            )
            log("SOURCE_COMPILE=PASS")

        except Exception:
            for target in reversed(written):
                try:
                    target.unlink()
                    log(f"ROLLED_BACK_NEW_FILE={target.relative_to(PROJECT)}")
                except Exception as rollback_error:
                    log(f"ROLLBACK_ERROR={target}:{rollback_error}")
            raise

        log("PHASE=TARGETED_TESTS")
        python = PROJECT / ".venv/Scripts/python.exe"
        if not python.is_file():
            raise RuntimeError("Project virtualenv Python not found.")

        targeted = subprocess.run(
            [
                str(python), "-m", "pytest", "-q",
                "tests/test_dialogue_observer.py",
                "tests/test_llm_client.py",
                "tests/test_model_tier_coordinator.py",
                "tests/test_model_runtime_config.py",
                "tests/test_tool_execution_loop.py",
            ],
            cwd=str(PROJECT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        log("TARGETED_EXIT_CODE=" + str(targeted.returncode))
        log("TARGETED_STDOUT_BEGIN")
        log(targeted.stdout)
        log("TARGETED_STDOUT_END")
        log("TARGETED_STDERR_BEGIN")
        log(targeted.stderr)
        log("TARGETED_STDERR_END")

        if targeted.returncode != 0:
            raise RuntimeError("Targeted tests failed. Patch files retained for review.")

        log("PHASE=FULL_TESTS")
        full = subprocess.run(
            [str(python), "-m", "pytest", "-q"],
            cwd=str(PROJECT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        log("FULL_EXIT_CODE=" + str(full.returncode))
        log("FULL_STDOUT_BEGIN")
        log(full.stdout)
        log("FULL_STDOUT_END")
        log("FULL_STDERR_BEGIN")
        log(full.stderr)
        log("FULL_STDERR_END")

        if full.returncode != 0:
            raise RuntimeError("Full test suite failed. Patch files retained for review.")

        log("PHASE=FINAL_HASHES")
        for relative in staged:
            path = PROJECT / relative
            if path.is_file():
                log(f"SHA256={relative}:{sha(path)}")

        log("PATCH_STATUS=SUCCESS")
        log("SOURCE_SCOPE=Rigby2D-Agent only")
        log("MCP_SOURCE_MODIFIED=False")
        log("ORIGINAL_RIGBY2D_MODIFIED=False")
        REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
        print("PATCH_STATUS=SUCCESS")
        print("REPORT=" + str(REPORT))
        return 0

    except Exception as exc:
        log("PATCH_STATUS=FAILED")
        log("ERROR=" + repr(exc))
        log(traceback.format_exc())
        REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
        print("PATCH_STATUS=FAILED")
        print("ERROR=" + repr(exc))
        print("REPORT=" + str(REPORT))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
