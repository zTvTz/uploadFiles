from pathlib import Path
import hashlib
import json
import shutil
import sys
import traceback

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
BACKUP = PROJECT / "backups" / "dialogue-observer-baseline-20261230-215544"
OUTPUT = Path(sys.argv[1])
REPORT = Path(sys.argv[2])

EXPECTED = {
    "src/rigby2d_agent/llm_client.py": "A7D7380081FB714EAAD77FB864A952AF157C76FBC93C4DA7B55C504CF75B9EE3",
    "src/rigby2d_agent/model_tier_coordinator.py": "650B1BF07A001CDA9F543EF146B598F61C7ABB51A48B90597357974501480D5A",
    "src/rigby2d_agent/model_runtime_config.py": "55191A49C5DE494E48B49242A8633C6A32D97C0E2917B2DCD0F7C74091D994A2",
    "src/rigby2d_agent/task_understanding.py": "4AEF746E1F18ADC350F892D4B5E3A8BC77B7A3B552B92792E45AA2301972A198",
    "src/rigby2d_agent/dynamic_planner.py": "66E95950A19A7B8F4F740326E542D30CA228344DDBA524768DABDAAAB4E9706B",
    "src/rigby2d_agent/tool_execution_loop.py": "3D9EB7C20F87E6DD819C64B9B7F087476B2700BFA1050758977CCFB5B199AE21",
    "src/rigby2d_agent/execution_controller.py": "1BA01ACC0943B8146E542009A0291574C5A7BBE0EA90F081A3895A10887C3948",
}

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest().upper()

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected one anchor, found {count}")
    return source.replace(old, new, 1)

def main():
    log = []
    modified = []
    try:
        log.append("PHASE=BASELINE_CHECK")
        for rel, expected in EXPECTED.items():
            src = PROJECT / rel
            bak = BACKUP / rel
            if not src.is_file():
                raise RuntimeError(f"Source missing: {rel}")
            if not bak.is_file():
                raise RuntimeError(f"Backup missing: {rel}")
            src_hash = sha(src)
            bak_hash = sha(bak)
            log.append(f"SOURCE {rel} {src_hash}")
            log.append(f"BACKUP {rel} {bak_hash}")
            if src_hash != expected:
                raise RuntimeError(f"Source changed since inspection: {rel}")
            if bak_hash != expected:
                raise RuntimeError(f"Backup hash mismatch: {rel}")

        log.append("BASELINE_CHECK=PASS")

        observer_path = PROJECT / "src/rigby2d_agent/dialogue_observer.py"
        if observer_path.exists():
            raise RuntimeError("dialogue_observer.py already exists; refusing overwrite.")

        # New independent observer. It deliberately excludes hidden reasoning.
        observer_source = r'''"""Opt-in, privacy-conscious observer for visible model/tool dialogue."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Mapping
from typing import Any


_SECRET_KEY = re.compile(
    r"(api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret|authorization|cookie)",
    re.IGNORECASE,
)
_PRIVATE_BLOCK = re.compile(
    r"<(?:think|analysis|reasoning)>.*?</(?:think|analysis|reasoning)>",
    re.IGNORECASE | re.DOTALL,
)
_MAX_TEXT = 12000


def _clean_text(value: str) -> str:
    value = _PRIVATE_BLOCK.sub("[hidden reasoning omitted]", value)
    if len(value) > _MAX_TEXT:
        value = value[:_MAX_TEXT] + "…[truncated]"
    return value


def _safe(value: Any, key: str = "") -> Any:
    if key and _SECRET_KEY.search(key):
        return "[REDACTED]"
    if isinstance(value, str):
        return _clean_text(value)
    if isinstance(value, Mapping):
        return {str(k): _safe(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(item) for item in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _clean_text(str(value))


class DialogueObserver:
    """Writes visible model/tool events to JSONL and optionally the console."""

    def __init__(self, path: str | None = None, *, console: bool = False):
        if path is not None and (not isinstance(path, str) or not path.strip()):
            raise ValueError("Dialogue log path must be a non-empty string or None.")
        if not isinstance(console, bool):
            raise TypeError("console must be bool.")
        self.path = Path(path).expanduser() if path else None
        self.console = console
        self._lock = threading.Lock()

    @staticmethod
    def _message(message):
        return {
            "role": message.role,
            "name": message.name,
            "tool_call_id": message.tool_call_id,
            "content": message.content,
            "tool_calls": [
                {
                    "id": call.id,
                    "name": call.name,
                    "arguments": dict(call.arguments),
                }
                for call in message.tool_calls
            ],
        }

    def _emit(self, event: str, **fields):
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            **_safe(fields),
        }
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"), default=str)
        with self._lock:
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as stream:
                    stream.write(line + "\n")
            if self.console:
                print(f"[RIGBY-DIALOGUE] {line}", flush=True)

    def model_request(self, endpoint, request, request_id):
        self._emit(
            "model_request",
            request_id=request_id,
            tier=endpoint.tier.value,
            provider=endpoint.provider,
            model_id=endpoint.model_id,
            phase=request.phase or "unspecified",
            task_id=request.task_id,
            messages=[self._message(item) for item in request.messages],
            tools=[item.name for item in request.tools],
        )

    def model_response(self, endpoint, request, request_id, response, duration_ms):
        self._emit(
            "model_response",
            request_id=request_id,
            tier=endpoint.tier.value,
            provider=endpoint.provider,
            model_id=endpoint.model_id,
            phase=request.phase or "unspecified",
            task_id=request.task_id,
            duration_ms=round(duration_ms, 2),
            finish_reason=response.finish_reason,
            usage=dict(response.usage) if response.usage is not None else None,
            message=self._message(response.message),
        )

    def model_error(self, endpoint, request, request_id, error, duration_ms):
        self._emit(
            "model_error",
            request_id=request_id,
            tier=endpoint.tier.value,
            provider=endpoint.provider,
            model_id=endpoint.model_id,
            phase=request.phase or "unspecified",
            task_id=request.task_id,
            duration_ms=round(duration_ms, 2),
            error_type=type(error).__name__,
            error=str(error),
        )

    def tool_event(self, event, tool_call, *, task_id=None, result=None, error=None):
        self._emit(
            "tool_" + event,
            task_id=task_id,
            tool_call_id=tool_call.id,
            tool_name=tool_call.name,
            arguments=dict(tool_call.arguments),
            result=result,
            error=error,
        )
'''

        # Read, patch, and retain original bytes for rollback.
        originals = {}
        patched = {}

        rel = "src/rigby2d_agent/llm_client.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        originals[rel] = path.read_bytes()
        text = replace_once(
            text,
            '    response_format: Mapping[str, Any] | None = None\n',
            '    response_format: Mapping[str, Any] | None = None\n'
            '    phase: str | None = None\n'
            '    task_id: str | None = None\n',
            "LLMRequest context fields",
        )
        text = replace_once(
            text,
            '        if self.response_format is not None and not isinstance(self.response_format, Mapping):\n'
            '            raise TypeError("response_format must be a mapping or None.")\n',
            '        if self.response_format is not None and not isinstance(self.response_format, Mapping):\n'
            '            raise TypeError("response_format must be a mapping or None.")\n'
            '        if self.phase is not None and (not isinstance(self.phase, str) or not self.phase.strip()):\n'
            '            raise ValueError("phase must be a non-empty string or None.")\n'
            '        if self.task_id is not None and (not isinstance(self.task_id, str) or not self.task_id.strip()):\n'
            '            raise ValueError("task_id must be a non-empty string or None.")\n',
            "LLMRequest context validation",
        )
        patched[rel] = text

        rel = "src/rigby2d_agent/task_understanding.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        originals[rel] = path.read_bytes()
        text = replace_once(
            text,
            '            response_format={"type": "json_object"},\n',
            '            response_format={"type": "json_object"},\n'
            '            phase="task_understanding",\n'
            '            task_id=task_id,\n',
            "task understanding phase",
        )
        patched[rel] = text

        rel = "src/rigby2d_agent/dynamic_planner.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        originals[rel] = path.read_bytes()
        text = replace_once(
            text,
            '            max_output_tokens=self.max_output_tokens,\n'
            '        )\n\n        try:\n            response = await complete_with_model_escalation(\n',
            '            max_output_tokens=self.max_output_tokens,\n'
            '            phase="planning",\n'
            '            task_id=task_id,\n'
            '        )\n\n        try:\n            response = await complete_with_model_escalation(\n',
            "planner phase",
        )
        patched[rel] = text

        rel = "src/rigby2d_agent/model_tier_coordinator.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        originals[rel] = path.read_bytes()
        text = replace_once(
            text,
            'import threading\nimport uuid\n',
            'import threading\nimport time\nimport uuid\n',
            "coordinator time import",
        )
        text = replace_once(
            text,
            '        event_callback: EventCallback | None = None,\n'
            '        usage_policy: ModelUsagePolicy = ModelUsagePolicy.AUTO,\n',
            '        event_callback: EventCallback | None = None,\n'
            '        usage_policy: ModelUsagePolicy = ModelUsagePolicy.AUTO,\n'
            '        dialogue_observer=None,\n',
            "coordinator observer argument",
        )
        text = replace_once(
            text,
            '        self._event_callback = event_callback\n'
            '        self._policy_lock = threading.Lock()\n',
            '        self._event_callback = event_callback\n'
            '        if dialogue_observer is not None and not all(\n'
            '            callable(getattr(dialogue_observer, name, None))\n'
            '            for name in ("model_request", "model_response", "model_error")\n'
            '        ):\n'
            '            raise TypeError("dialogue_observer does not implement the observer contract.")\n'
            '        self.dialogue_observer = dialogue_observer\n'
            '        self._policy_lock = threading.Lock()\n',
            "coordinator observer storage",
        )
        text = replace_once(
            text,
            '    async def _call_cloud(\n',
            '    def _observe_request(self, endpoint, request, request_id):\n'
            '        observer = self.dialogue_observer\n'
            '        if observer is not None:\n'
            '            try:\n'
            '                observer.model_request(endpoint, request, request_id)\n'
            '            except Exception:\n'
            '                pass\n'
            '\n'
            '    def _observe_response(self, endpoint, request, request_id, response, started):\n'
            '        observer = self.dialogue_observer\n'
            '        if observer is not None:\n'
            '            try:\n'
            '                observer.model_response(\n'
            '                    endpoint, request, request_id, response,\n'
            '                    (time.perf_counter() - started) * 1000,\n'
            '                )\n'
            '            except Exception:\n'
            '                pass\n'
            '\n'
            '    def _observe_error(self, endpoint, request, request_id, error, started):\n'
            '        observer = self.dialogue_observer\n'
            '        if observer is not None:\n'
            '            try:\n'
            '                observer.model_error(\n'
            '                    endpoint, request, request_id, error,\n'
            '                    (time.perf_counter() - started) * 1000,\n'
            '                )\n'
            '            except Exception:\n'
            '                pass\n'
            '\n'
            '    async def _call_cloud(\n',
            "coordinator observer helpers",
        )
        text = replace_once(
            text,
            '        try:\n            response = await endpoint.client.complete(request)\n\n'
            '            if not isinstance(response, LLMResponse):\n'
            '                raise TypeError("Cloud client returned a non-LLMResponse value.")\n\n'
            '        except Exception:\n',
            '        started = time.perf_counter()\n'
            '        self._observe_request(endpoint, request, request_id)\n'
            '        try:\n            response = await endpoint.client.complete(request)\n\n'
            '            if not isinstance(response, LLMResponse):\n'
            '                raise TypeError("Cloud client returned a non-LLMResponse value.")\n\n'
            '        except Exception as exc:\n'
            '            self._observe_error(endpoint, request, request_id, exc, started)\n',
            "cloud request observation",
        )
        text = replace_once(
            text,
            '        self._emit(\n            ModelTierEvent(\n                tier=ModelTier.CLOUD,\n'
            '                model_id=endpoint.model_id,\n'
            '                provider=endpoint.provider,\n'
            '                outcome="success",\n'
            '                request_id=request_id,\n'
            '                fallback_reason=fallback_reason,\n'
            '            )\n        )\n        return response\n',
            '        self._observe_response(endpoint, request, request_id, response, started)\n'
            '        self._emit(\n            ModelTierEvent(\n                tier=ModelTier.CLOUD,\n'
            '                model_id=endpoint.model_id,\n'
            '                provider=endpoint.provider,\n'
            '                outcome="success",\n'
            '                request_id=request_id,\n'
            '                fallback_reason=fallback_reason,\n'
            '            )\n        )\n        return response\n',
            "cloud response observation",
        )
        text = replace_once(
            text,
            '        try:\n            response = await local.client.complete(request)\n\n'
            '            if not isinstance(response, LLMResponse):\n'
            '                raise TypeError("Local client returned a non-LLMResponse value.")\n\n'
            '        except ModelProviderError as exc:\n',
            '        started = time.perf_counter()\n'
            '        self._observe_request(local, request, request_id)\n'
            '        try:\n            response = await local.client.complete(request)\n\n'
            '            if not isinstance(response, LLMResponse):\n'
            '                raise TypeError("Local client returned a non-LLMResponse value.")\n\n'
            '        except ModelProviderError as exc:\n'
            '            self._observe_error(local, request, request_id, exc, started)\n',
            "local provider observation",
        )
        # Other local exceptions are also captured without changing fallback behavior.
        text = replace_once(
            text,
            '        except (TimeoutError, ConnectionError) as exc:\n',
            '        except (TimeoutError, ConnectionError) as exc:\n'
            '            self._observe_error(local, request, request_id, exc, started)\n',
            "local network error observation",
        )
        text = replace_once(
            text,
            '        except Exception:\n            emit(\n                ModelTierEvent(\n                    tier=ModelTier.LOCAL,\n',
            '        except Exception as exc:\n            self._observe_error(local, request, request_id, exc, started)\n'
            '            emit(\n                ModelTierEvent(\n                    tier=ModelTier.LOCAL,\n',
            "local generic error observation",
        )
        text = replace_once(
            text,
            '        emit(\n            ModelTierEvent(\n                tier=ModelTier.LOCAL,\n'
            '                model_id=local.model_id,\n'
            '                provider=local.provider,\n'
            '                outcome="success",\n'
            '                request_id=request_id,\n'
            '            )\n        )\n        return response\n',
            '        self._observe_response(local, request, request_id, response, started)\n'
            '        emit(\n            ModelTierEvent(\n                tier=ModelTier.LOCAL,\n'
            '                model_id=local.model_id,\n'
            '                provider=local.provider,\n'
            '                outcome="success",\n'
            '                request_id=request_id,\n'
            '            )\n        )\n        return response\n',
            "local response observation",
        )
        patched[rel] = text

        rel = "src/rigby2d_agent/model_runtime_config.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        originals[rel] = path.read_bytes()
        text = replace_once(
            text,
            'from rigby2d_agent.model_audit import JsonlModelAuditSink\n',
            'from rigby2d_agent.model_audit import JsonlModelAuditSink\n'
            'from rigby2d_agent.dialogue_observer import DialogueObserver\n',
            "observer import",
        )
        text = replace_once(
            text,
            '    audit_sink = (\n'
            '        JsonlModelAuditSink(config.audit_path)\n'
            '        if config.audit_path is not None\n'
            '        else None\n'
            '    )\n',
            '    audit_sink = (\n'
            '        JsonlModelAuditSink(config.audit_path)\n'
            '        if config.audit_path is not None\n'
            '        else None\n'
            '    )\n'
            '    dialogue_path = environment.get("RIGBY_DIALOGUE_LOG_PATH")\n'
            '    if dialogue_path is not None and not dialogue_path.strip():\n'
            '        raise ModelRuntimeConfigurationError(\n'
            '            "RIGBY_DIALOGUE_LOG_PATH must be a non-empty path."\n'
            '        )\n'
            '    dialogue_console = _parse_bool(\n'
            '        environment.get("RIGBY_DIALOGUE_CONSOLE", "false"),\n'
            '        "RIGBY_DIALOGUE_CONSOLE",\n'
            '    )\n'
            '    dialogue_observer = (\n'
            '        DialogueObserver(dialogue_path.strip() if dialogue_path else None,\n'
            '                         console=dialogue_console)\n'
            '        if dialogue_path or dialogue_console else None\n'
            '    )\n',
            "observer runtime configuration",
        )
        text = replace_once(
            text,
            '        event_callback=combined_callback,\n'
            '        usage_policy=config.usage_policy,\n',
            '        event_callback=combined_callback,\n'
            '        usage_policy=config.usage_policy,\n'
            '        dialogue_observer=dialogue_observer,\n',
            "observer coordinator wiring",
        )
        patched[rel] = text

        rel = "src/rigby2d_agent/tool_execution_loop.py"
        path = PROJECT / rel
        text = path.read_text(encoding="utf-8")
        originals[rel] = path.read_bytes()
        text = replace_once(
            text,
            '        self.llm_client = llm_client\n'
            '        self.mcp_runtime = mcp_runtime\n',
            '        self.llm_client = llm_client\n'
            '        self.dialogue_observer = getattr(llm_client, "dialogue_observer", None)\n'
            '        self.mcp_runtime = mcp_runtime\n',
            "tool loop observer reference",
        )
        text = replace_once(
            text,
            '    async def _emit_event(self, event: str, tool_call) -> None:\n',
            '    def _observe_tool(self, event, tool_call, *, result=None, error=None):\n'
            '        observer = self.dialogue_observer\n'
            '        if observer is None:\n'
            '            return\n'
            '        try:\n'
            '            observer.tool_event(\n'
            '                event, tool_call, task_id=self.task_id,\n'
            '                result=result, error=error,\n'
            '            )\n'
            '        except Exception:\n'
            '            pass\n'
            '\n'
            '    async def _emit_event(self, event: str, tool_call) -> None:\n',
            "tool loop observer helper",
        )
        text = replace_once(
            text,
            '                max_output_tokens=self.max_output_tokens,\n'
            '            )\n\n            if self.escalation_session is None:\n',
            '                max_output_tokens=self.max_output_tokens,\n'
            '                phase="execution",\n'
            '                task_id=self.task_id,\n'
            '            )\n\n            if self.escalation_session is None:\n',
            "execution phase context",
        )
        text = replace_once(
            text,
            '                calls += 1\n                await self._emit_event("started", tool_call)\n',
            '                calls += 1\n                self._observe_tool("started", tool_call)\n'
            '                await self._emit_event("started", tool_call)\n',
            "tool started observer",
        )
        text = replace_once(
            text,
            '                    failed += 1\n                    await self._emit_event("failed", tool_call)\n'
            '                    messages.append(\n',
            '                    failed += 1\n                    self._observe_tool("failed", tool_call, error="Repeated tool failure blocked.")\n'
            '                    await self._emit_event("failed", tool_call)\n'
            '                    messages.append(\n',
            "repeated tool failure observer",
        )
        text = replace_once(
            text,
            '                    messages.append(\n'
            '                        self._tool_message(tool_call, payload)\n'
            '                    )\n'
            '                    succeeded += 1\n',
            '                    messages.append(\n'
            '                        self._tool_message(tool_call, payload)\n'
            '                    )\n'
            '                    succeeded += 1\n'
            '                    self._observe_tool("succeeded", tool_call, result=result)\n',
            "tool success observer",
        )
        text = replace_once(
            text,
            '                except ToolPermissionError as exc:\n'
            '                    failed_fingerprints.add(fingerprint)\n'
            '                    failed += 1\n'
            '                    await self._emit_event("failed", tool_call)\n',
            '                except ToolPermissionError as exc:\n'
            '                    failed_fingerprints.add(fingerprint)\n'
            '                    failed += 1\n'
            '                    self._observe_tool("failed", tool_call, error=str(exc))\n'
            '                    await self._emit_event("failed", tool_call)\n',
            "permission error observer",
        )
        text = replace_once(
            text,
            '                except ToolValidationError as exc:\n'
            '                    failed_fingerprints.add(fingerprint)\n'
            '                    failed += 1\n'
            '                    await self._emit_event("failed", tool_call)\n',
            '                except ToolValidationError as exc:\n'
            '                    failed_fingerprints.add(fingerprint)\n'
            '                    failed += 1\n'
            '                    self._observe_tool("failed", tool_call, error=str(exc))\n'
            '                    await self._emit_event("failed", tool_call)\n',
            "validation error observer",
        )
        text = replace_once(
            text,
            '                except Exception as exc:\n'
            '                    failed_fingerprints.add(fingerprint)\n'
            '                    failed += 1\n'
            '                    await self._emit_event("failed", tool_call)\n',
            '                except Exception as exc:\n'
            '                    failed_fingerprints.add(fingerprint)\n'
            '                    failed += 1\n'
            '                    self._observe_tool("failed", tool_call, error=f"{type(exc).__name__}: {exc}")\n'
            '                    await self._emit_event("failed", tool_call)\n',
            "generic tool error observer",
        )
        patched[rel] = text

        # Validate all patch text before touching any source.
        for rel, value in patched.items():
            compile(value, rel, "exec")
            log.append(f"PATCH_PRECHECK=PASS {rel}")

        # Write new observer and patched sources. Roll back on any write error.
        observer_path.parent.mkdir(parents=True, exist_ok=True)
        observer_path.write_text(observer_source, encoding="utf-8", newline="\n")
        modified.append(str(observer_path))

        for rel, value in patched.items():
            path = PROJECT / rel
            path.write_text(value, encoding="utf-8", newline="\n")
            modified.append(str(path))
            log.append(f"PATCHED={rel}")
            log.append(f"NEW_SHA256={rel} {sha(path)}")

        log.append("PATCH_STATUS=SUCCESS")
    except Exception as exc:
        log.append("PATCH_STATUS=FAILED")
        log.append(f"ERROR={type(exc).__name__}: {exc}")
        log.append(traceback.format_exc())
        # Restore only files changed by this patch, from the exact in-memory originals.
        for item in reversed(modified):
            p = Path(item)
            if p.name == "dialogue_observer.py":
                try:
                    p.unlink()
                except FileNotFoundError:
                    pass
                continue
            rel = p.relative_to(PROJECT).as_posix()
            if rel in originals:
                p.write_bytes(originals[rel])
                log.append(f"ROLLED_BACK={rel}")
    finally:
        REPORT.write_text("\n".join(log) + "\n", encoding="utf-8")
    return 0 if "PATCH_STATUS=SUCCESS" in log else 1

if __name__ == "__main__":
    raise SystemExit(main())
