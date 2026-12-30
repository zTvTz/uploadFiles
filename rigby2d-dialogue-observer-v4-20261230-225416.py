from pathlib import Path
import hashlib
import json
import py_compile
import shutil
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
REPORT = Path(sys.argv[1])

EXPECTED = {
    "src/rigby2d_agent/llm_client.py": "A7D7380081FB714EAAD77FB864A952AF157C76FBC93C4DA7B55C504CF75B9EE3",
    "src/rigby2d_agent/model_tier_coordinator.py": "650B1BF07A001CDA9F543EF146B598F61C7ABB51A48B90597357974501480D5A",
    "src/rigby2d_agent/model_runtime_config.py": "55191A49C5DE494E48B49242A8633C6A32D97C0E2917B2DCD0F7C74091D994A2",
    "src/rigby2d_agent/tool_execution_loop.py": "3D9EB7C20F87E6DD819C64B9B7F087476B2700BFA1050758977CCFB5B199AE21",
    "src/rigby2d_agent/model_escalation_flow.py": "EB443E8AD3CE2877E68371E87BD733049979E1675FC0F126178E775BF6A19982",
}

def sha_bytes(data):
    return hashlib.sha256(data).hexdigest().upper()

def sha_file(path):
    return sha_bytes(path.read_bytes())

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one anchor, found {count}"
        )
    return source.replace(old, new, 1)

def encode_source(text, original=None):
    newline = "\n"
    bom = b""
    if original is not None:
        if original.startswith(b"\xef\xbb\xbf"):
            bom = b"\xef\xbb\xbf"
        if b"\r\n" in original:
            newline = "\r\n"
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return bom + normalized.replace("\n", newline).encode("utf-8")

def main():
    log = []
    originals = {}
    staged = {}
    written = []
    backup_dir = None

    def say(value):
        log.append(str(value))

    def save_report():
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text("\n".join(log) + "\n", encoding="utf-8")

    def rollback():
        say("PHASE=ROLLBACK")
        for relative in reversed(list(staged.keys())):
            target = PROJECT / relative
            if relative in originals:
                target.write_bytes(originals[relative])
                say(f"RESTORED={relative}")
            elif target.exists():
                target.unlink()
                say(f"REMOVED_NEW_FILE={relative}")
        for relative, raw in originals.items():
            actual = sha_file(PROJECT / relative)
            expected = sha_bytes(raw)
            if actual != expected:
                say(f"ROLLBACK_VERIFY_FAILED={relative}")
                raise RuntimeError("Rollback hash verification failed.")
        say("ROLLBACK_STATUS=VERIFIED")

    try:
        say("PHASE=SOURCE_PRECHECK")

        for relative, expected in EXPECTED.items():
            path = PROJECT / relative
            if not path.is_file():
                raise RuntimeError(f"Source file missing: {relative}")
            actual = sha_file(path)
            if actual != expected:
                raise RuntimeError(
                    f"Source hash mismatch: {relative}; "
                    f"expected={expected}; actual={actual}"
                )
            originals[relative] = path.read_bytes()
            say(f"SOURCE_MATCH={relative}")

        new_module = "src/rigby2d_agent/dialogue_observer.py"
        new_test = "tests/test_dialogue_observer.py"

        if (PROJECT / new_module).exists():
            raise RuntimeError(f"Refusing to overwrite {new_module}")
        if (PROJECT / new_test).exists():
            raise RuntimeError(f"Refusing to overwrite {new_test}")

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_dir = PROJECT / "backups" / f"dialogue-observer-v2-{stamp}"
        backup_dir.mkdir(parents=True, exist_ok=False)

        for relative, raw in originals.items():
            backup_file = backup_dir / relative
            backup_file.parent.mkdir(parents=True, exist_ok=True)
            backup_file.write_bytes(raw)
            if sha_file(backup_file) != sha_bytes(raw):
                raise RuntimeError(f"Backup verification failed: {relative}")
            say(f"BACKUP_VERIFIED={relative}")

        say(f"BACKUP_DIR={backup_dir}")
        say("PHASE=PATCH_STAGING")

        def read(relative):
            return originals[relative].decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")

        # 1. LLMRequest: add metadata fields that are not sent to providers.
        relative = "src/rigby2d_agent/llm_client.py"
        source = read(relative)
        source = replace_once(
            source,
            "    response_format: Mapping[str, Any] | None = None\n",
            "    response_format: Mapping[str, Any] | None = None\n"
            "    phase: str | None = None\n"
            "    task_id: str | None = None\n",
            "LLMRequest metadata",
        )
        staged[relative] = source

        # 2. Generic observer module.
        observer = r'''"""Opt-in structured dialogue logging for model and tool activity."""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Mapping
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
        lambda match: (match.group(1) or match.group(2) or "") + "[REDACTED]",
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
    if isinstance(value, Mapping):
        return {
            str(k): _clean(v, str(k))
            for k, v in value.items()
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
    """Append structured records; observation errors never affect execution."""

    def __init__(self, *, log_path: str | None = None, console: bool = False):
        if log_path is not None:
            if not isinstance(log_path, str) or not log_path.strip():
                raise ValueError("log_path must be a non-empty string or None")
        if not isinstance(console, bool):
            raise TypeError("console must be bool")
        self._path = Path(log_path).expanduser() if log_path else None
        self._console = console
        self._lock = threading.Lock()

    def _write(self, event: str, **fields) -> None:
        payload = {
            "schema_version": "1.0",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            **_clean(fields),
        }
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
            return

    def record_model_request(
        self, *, request_id, phase, task_id, tier, provider, model_id,
        fallback_reason, request
    ):
        messages = [
            _message_dict(message)
            for message in request.messages
            if message.role != "system"
        ]
        tools = [
            {"name": tool.name, "description": _clean_text(tool.description)}
            for tool in request.tools
        ]
        self._write(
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
        )

    def record_model_response(
        self, *, request_id, phase, task_id, tier, provider, model_id,
        duration_ms, response
    ):
        usage = dict(response.usage) if response.usage is not None else None
        self._write(
            "model_response",
            request_id=request_id,
            phase=phase,
            task_id=task_id,
            tier=tier,
            provider=provider,
            model_id=model_id,
            duration_ms=duration_ms,
            finish_reason=response.finish_reason,
            usage=usage,
            message=_message_dict(response.message),
        )

    def record_model_error(
        self, *, request_id, phase, task_id, tier, provider, model_id,
        duration_ms, error
    ):
        self._write(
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
        )

    def record_tool_event(self, *, event, task_id, tool_call, payload=None):
        self._write(
            "tool_" + str(event),
            task_id=task_id,
            tool_call_id=getattr(tool_call, "id", None),
            tool_name=getattr(tool_call, "name", None),
            arguments=_clean(dict(getattr(tool_call, "arguments", {}) or {})),
            payload=_clean(payload) if payload is not None else None,
        )
'''
        staged[new_module] = observer

        # 3. Coordinator: observe actual endpoint calls, both local and cloud.
        relative = "src/rigby2d_agent/model_tier_coordinator.py"
        source = read(relative)
        source = replace_once(
            source,
            "import threading\n",
            "import threading\nimport time\n",
            "coordinator time import",
        )
        source = replace_once(
            source,
            "        usage_policy: ModelUsagePolicy = ModelUsagePolicy.AUTO,\n",
            "        usage_policy: ModelUsagePolicy = ModelUsagePolicy.AUTO,\n"
            "        dialogue_observer=None,\n",
            "coordinator constructor parameter",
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

        helper = '''    @property
    def dialogue_observer(self):
        return self._dialogue_observer

    def _observe_dialogue(self, method: str, **fields) -> None:
        observer = self._dialogue_observer
        callback = getattr(observer, method, None) if observer is not None else None
        if not callable(callback):
            return
        try:
            callback(**fields)
        except Exception:
            # Logging must never affect model routing or task execution.
            pass

    async def _complete_observed(
        self,
        endpoint: ModelTierEndpoint,
        request: LLMRequest,
        *,
        request_id: str,
        fallback_reason: str | None,
    ) -> LLMResponse:
        started = time.monotonic()
        metadata = {
            "request_id": request_id,
            "phase": request.phase or "unspecified",
            "task_id": request.task_id,
            "tier": endpoint.tier.value,
            "provider": endpoint.provider,
            "model_id": endpoint.model_id,
        }
        self._observe_dialogue(
            "record_model_request",
            **metadata,
            fallback_reason=fallback_reason,
            request=request,
        )
        try:
            response = await endpoint.client.complete(request)
            if not isinstance(response, LLMResponse):
                raise TypeError("Model endpoint returned a non-LLMResponse value.")
        except Exception as exc:
            self._observe_dialogue(
                "record_model_error",
                **metadata,
                duration_ms=round((time.monotonic() - started) * 1000),
                error=exc,
            )
            raise

        self._observe_dialogue(
            "record_model_response",
            **metadata,
            duration_ms=round((time.monotonic() - started) * 1000),
            response=response,
        )
        return response

'''
        source = replace_once(
            source,
            "    async def _call_cloud(\n",
            helper + "    async def _call_cloud(\n",
            "coordinator observer methods",
        )
        source = replace_once(
            source,
            "        try:\n"
            "            response = await endpoint.client.complete(request)\n"
            "\n"
            "            if not isinstance(response, LLMResponse):\n"
            "                raise TypeError(\"Cloud client returned a non-LLMResponse value.\")\n",
            "        try:\n"
            "            response = await self._complete_observed(\n"
            "                endpoint, request, request_id=request_id,\n"
            "                fallback_reason=fallback_reason,\n"
            "            )\n"
            "\n"
            "            if not isinstance(response, LLMResponse):\n"
            "                raise TypeError(\"Cloud client returned a non-LLMResponse value.\")\n",
            "cloud model invocation",
        )
        source = replace_once(
            source,
            "            response = await local.client.complete(request)\n",
            "            response = await self._complete_observed(\n"
            "                local, request, request_id=request_id,\n"
            "                fallback_reason=None,\n"
            "            )\n",
            "local model invocation",
        )
        staged[relative] = source

        # 4. Runtime configuration, opt-in only.
        relative = "src/rigby2d_agent/model_runtime_config.py"
        source = read(relative)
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
            "runtime observer construction",
        )
        source = replace_once(
            source,
            "        event_callback=combined_callback,\n"
            "        usage_policy=config.usage_policy,\n",
            "        event_callback=combined_callback,\n"
            "        usage_policy=config.usage_policy,\n"
            "        dialogue_observer=dialogue_observer,\n",
            "runtime coordinator wiring",
        )
        staged[relative] = source

        # 5. Carry phase/task metadata through the escalation entry point.
        relative = "src/rigby2d_agent/model_escalation_flow.py"
        source = read(relative)
        source = replace_once(
            source,
            "import json\n",
            "import json\nfrom dataclasses import replace\n",
            "escalation flow dataclasses import",
        )
        source = replace_once(
            source,
            "    if session is None:\n"
            "        return await llm_client.complete(request)\n\n"
            "    if not isinstance(request, LLMRequest):\n"
            "        raise TypeError(\"request must be an LLMRequest\")\n",
            "    if not isinstance(request, LLMRequest):\n"
            "        raise TypeError(\"request must be an LLMRequest\")\n"
            "    request = replace(request, phase=phase, task_id=task_id)\n\n"
            "    if session is None:\n"
            "        return await llm_client.complete(request)\n",
            "escalation metadata propagation",
        )
        source = replace_once(
            source,
            "            response_format=request.response_format,\n",
            "            response_format=request.response_format,\n"
            "            phase=request.phase,\n"
            "            task_id=request.task_id,\n",
            "escalation current request metadata",
        )
        staged[relative] = source

        # 6. Tool execution: phase metadata and tool event/result recording.
        relative = "src/rigby2d_agent/tool_execution_loop.py"
        source = read(relative)
        source = replace_once(
            source,
            "    async def _emit_event(self, event: str, tool_call) -> None:\n"
            "        if self.event_callback is None:\n"
            "            return\n\n"
            "        result = self.event_callback(event, tool_call)\n"
            "        if inspect.isawaitable(result):\n"
            "            await result\n",
            "    async def _emit_event(\n"
            "        self, event: str, tool_call, payload=None\n"
            "    ) -> None:\n"
            "        target = self.llm_client\n"
            "        if self.escalation_session is not None:\n"
            "            target = getattr(self.escalation_session, '_coordinator', target)\n"
            "        observer = getattr(target, 'dialogue_observer', None)\n"
            "        callback = getattr(observer, 'record_tool_event', None)\n"
            "        if callable(callback):\n"
            "            try:\n"
            "                callback(\n"
            "                    event=event,\n"
            "                    task_id=self.task_id,\n"
            "                    tool_call=tool_call,\n"
            "                    payload=payload,\n"
            "                )\n"
            "            except Exception:\n"
            "                pass\n"
            "        if self.event_callback is None:\n"
            "            return\n\n"
            "        result = self.event_callback(event, tool_call)\n"
            "        if inspect.isawaitable(result):\n"
            "            await result\n",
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
            '                    await self._emit_event("succeeded", tool_call)\n',
            '                    await self._emit_event(\n'
            '                        "succeeded", tool_call, payload=payload\n'
            '                    )\n',
            "tool success result observer",
        )
        staged[relative] = source

        # 7. Observer tests.
        test_source = r'''import json

from rigby2d_agent.dialogue_observer import DialogueObserver
from rigby2d_agent.llm_client import (
    LLMMessage,
    LLMRequest,
    LLMResponse,
    ToolCall,
)


def test_model_request_and_response_are_recorded(tmp_path):
    log = tmp_path / "dialogue.jsonl"
    observer = DialogueObserver(log_path=str(log))
    request = LLMRequest(
        messages=(
            LLMMessage(role="system", content="system prompt must not be logged"),
            LLMMessage(role="user", content="Inspect the project."),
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
            content="I will inspect it. <think>hidden text</think>Done.",
        ),
        finish_reason="stop",
        usage={"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
    )
    observer.record_model_response(
        request_id="req-1",
        phase="task_understanding",
        task_id="task-1",
        tier="local",
        provider="llama.cpp",
        model_id="test-model",
        duration_ms=25,
        response=response,
    )
    raw = log.read_text(encoding="utf-8")
    records = [json.loads(line) for line in raw.splitlines()]
    assert [item["event"] for item in records] == [
        "model_request", "model_response"
    ]
    assert "system prompt must not be logged" not in raw
    assert records[0]["messages"][0]["content"] == "Inspect the project."
    assert "hidden text" not in raw
    assert "[hidden reasoning omitted]" in records[1]["message"]["content"]
    assert records[1]["usage"]["total_tokens"] == 20


def test_tool_arguments_and_payload_are_redacted(tmp_path):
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
        payload={"access_token": "secret-value"},
    )
    raw = log.read_text(encoding="utf-8")
    record = json.loads(raw)
    assert record["arguments"]["api_key"] == "[REDACTED]"
    assert record["payload"]["access_token"] == "[REDACTED]"
    assert "do-not-log" not in raw
    assert "secret-value" not in raw


def test_observer_failure_does_not_raise(tmp_path):
    target = tmp_path / "occupied"
    target.write_text("file", encoding="utf-8")
    observer = DialogueObserver(log_path=str(target / "child.jsonl"))
    call = ToolCall(id="call-2", name="test_tool", arguments={})
    observer.record_tool_event(
        event="failed",
        task_id=None,
        tool_call=call,
        payload={"ok": False},
    )


def test_console_output_is_opt_in(capsys):
    observer = DialogueObserver(console=True)
    call = ToolCall(id="call-3", name="test_tool", arguments={})
    observer.record_tool_event(
        event="started",
        task_id="task-3",
        tool_call=call,
    )
    output = capsys.readouterr().out
    assert "[RIGBY DIALOGUE]" in output
    assert "tool_started" in output
'''
        staged["tests/test_dialogue_observer.py"] = test_source

        say("STAGED_FILES=" + ",".join(staged.keys()))

        # Compile staged files before modifying the project.
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            for relative, content in staged.items():
                candidate = temp_root / Path(relative).name
                candidate.write_text(content, encoding="utf-8")
                py_compile.compile(str(candidate), doraise=True)
        say("STAGED_COMPILE=PASS")

        # Recheck source hashes immediately before the write phase.
        for relative, expected in EXPECTED.items():
            if sha_file(PROJECT / relative) != expected:
                raise RuntimeError(f"Source changed during patch staging: {relative}")

        say("PHASE=WRITE")
        try:
            for relative, content in staged.items():
                target = PROJECT / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                if relative not in originals and target.exists():
                    raise RuntimeError(f"Refusing to overwrite unexpected new file: {relative}")
                original = originals.get(relative)
                if relative in originals and target.read_bytes() != original:
                    raise RuntimeError(f"Source changed before write: {relative}")
                target.write_bytes(encode_source(content, original))
                written.append(relative)
                say(f"WRITTEN={relative}")

            for relative in staged:
                py_compile.compile(str(PROJECT / relative), doraise=True)
            say("SOURCE_COMPILE=PASS")

            python = PROJECT / ".venv" / "Scripts" / "python.exe"
            if not python.is_file():
                raise RuntimeError("Project virtualenv Python not found.")

            say("PHASE=TARGETED_TESTS")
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
            say(f"TARGETED_EXIT_CODE={targeted.returncode}")
            say("TARGETED_STDOUT_BEGIN")
            say(targeted.stdout)
            say("TARGETED_STDOUT_END")
            say("TARGETED_STDERR_BEGIN")
            say(targeted.stderr)
            say("TARGETED_STDERR_END")
            if targeted.returncode != 0:
                raise RuntimeError("Targeted tests failed.")

            say("PHASE=FULL_TESTS")
            full = subprocess.run(
                [str(python), "-m", "pytest", "-q"],
                cwd=str(PROJECT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            say(f"FULL_EXIT_CODE={full.returncode}")
            say("FULL_STDOUT_BEGIN")
            say(full.stdout)
            say("FULL_STDOUT_END")
            say("FULL_STDERR_BEGIN")
            say(full.stderr)
            say("FULL_STDERR_END")
            if full.returncode != 0:
                raise RuntimeError("Full test suite failed.")

        except Exception:
            rollback()
            raise

        say("PHASE=FINAL_VERIFICATION")
        for relative in staged:
            path = PROJECT / relative
            say(f"SHA256={relative}:{sha_file(path)}")

        say("PATCH_STATUS=SUCCESS")
        say("MCP_SOURCE_MODIFIED=False")
        say("ORIGINAL_RIGBY2D_MODIFIED=False")
        say("MODEL_ROUTING_OR_PERMISSIONS_CHANGED=False")
        say(f"BACKUP_DIR={backup_dir}")
        save_report()
        print("PATCH_STATUS=SUCCESS")
        print("REPORT=" + str(REPORT))
        print("BACKUP_DIR=" + str(backup_dir))
        return 0

    except Exception as exc:
        say("PATCH_STATUS=FAILED")
        say("ERROR=" + repr(exc))
        say(traceback.format_exc())
        save_report()
        print("PATCH_STATUS=FAILED")
        print("ERROR=" + repr(exc))
        print("REPORT=" + str(REPORT))
        if backup_dir is not None:
            print("BACKUP_DIR=" + str(backup_dir))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
