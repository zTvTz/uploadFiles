import hashlib
from pathlib import Path

project = Path(r"D:\AIProjects\Rigby2D-Agent")
source = project / "src" / "rigby2d_agent" / "task_understanding.py"
test_file = project / "tests" / "test_task_understanding_diagnostics.py"

expected_hash = "AC7EDCA35A596EE70F43241BC48A8A44600095BA2A99512491684B1198EAFC19"

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()

if sha256(source) != expected_hash:
    raise RuntimeError("Source hash changed after PowerShell precheck.")

if test_file.exists():
    raise RuntimeError("Diagnostic test file already exists.")

text = source.read_text(encoding="utf-8")

old_imports = (
    "import json\n"
    "import math\n"
    "from dataclasses import dataclass\n"
    "from typing import Any\n"
)
new_imports = (
    "import json\n"
    "import math\n"
    "import os\n"
    "from dataclasses import dataclass\n"
    "from datetime import datetime, timezone\n"
    "from pathlib import Path\n"
    "from typing import Any\n"
    "from uuid import uuid4\n"
)

if text.count(old_imports) != 1:
    raise RuntimeError("Import anchor is not unique.")

text = text.replace(old_imports, new_imports, 1)

class_anchor = "class TaskUnderstanding:\n"

helper = '''def _write_parse_failure_diagnostic(
    content: str,
    response: Any,
) -> str | None:
    """Persist raw model output only when explicitly enabled."""
    diagnostic_dir = os.environ.get(
        "RIGBY_TASK_UNDERSTANDING_DIAGNOSTIC_DIR"
    )
    if not diagnostic_dir:
        return None

    try:
        directory = Path(diagnostic_dir)
        directory.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now(timezone.utc).strftime(
            "%Y%m%dT%H%M%S%fZ"
        )
        path = directory / (
            f"task-understanding-parse-failure-{timestamp}-"
            f"{uuid4().hex}.json"
        )

        usage = response.usage
        if usage is not None:
            try:
                usage = dict(usage)
            except (TypeError, ValueError):
                usage = str(usage)

        payload = {
            "schema_version": "1.0",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "finish_reason": response.finish_reason,
            "usage": usage,
            "content_length": len(content),
            "content": content,
        }

        with path.open("x", encoding="utf-8", newline="\\n") as stream:
            json.dump(
                payload,
                stream,
                ensure_ascii=False,
                indent=2,
                default=str,
            )
            stream.write("\\n")

        return str(path)
    except Exception as exc:
        # A diagnostic write failure must not mask the JSON parse failure.
        return f"diagnostic_write_failed:{type(exc).__name__}:{exc}"


'''

if text.count(class_anchor) != 1:
    raise RuntimeError("TaskUnderstanding class anchor is not unique.")

text = text.replace(class_anchor, helper + class_anchor, 1)

old_parse = '''        except (json.JSONDecodeError, ValueError) as exc:
            raise TaskUnderstandingError(
                f"LLM response is not strict valid JSON: {exc}"
            ) from exc
'''

new_parse = '''        except (json.JSONDecodeError, ValueError) as exc:
            diagnostic = _write_parse_failure_diagnostic(
                content,
                response,
            )
            message = f"LLM response is not strict valid JSON: {exc}"
            if diagnostic:
                message += f" [diagnostic: {diagnostic}]"
            raise TaskUnderstandingError(message) from exc
'''

if text.count(old_parse) != 1:
    raise RuntimeError("JSON exception anchor is not unique.")

text = text.replace(old_parse, new_parse, 1)

test_content = r'''import json
from types import SimpleNamespace

from rigby2d_agent.task_understanding import (
    _write_parse_failure_diagnostic,
)


def test_diagnostic_saves_exact_raw_response_and_metadata(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv(
        "RIGBY_TASK_UNDERSTANDING_DIAGNOSTIC_DIR",
        str(tmp_path),
    )

    raw = '{"schema_version":"1.0",\n  "goal":'
    response = SimpleNamespace(
        finish_reason="length",
        usage={"completion_tokens": 700},
    )

    result = _write_parse_failure_diagnostic(raw, response)

    assert result is not None
    path = tmp_path / result.split("/")[-1] if "/" in result else tmp_path / result.split("\\")[-1]
    assert path.is_file()

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["content"] == raw
    assert payload["content_length"] == len(raw)
    assert payload["finish_reason"] == "length"
    assert payload["usage"]["completion_tokens"] == 700


def test_diagnostic_is_disabled_without_environment_variable(
    tmp_path,
    monkeypatch,
):
    monkeypatch.delenv(
        "RIGBY_TASK_UNDERSTANDING_DIAGNOSTIC_DIR",
        raising=False,
    )

    response = SimpleNamespace(
        finish_reason="stop",
        usage=None,
    )

    result = _write_parse_failure_diagnostic("{invalid json", response)

    assert result is None
    assert list(tmp_path.iterdir()) == []
'''

source.write_text(text, encoding="utf-8", newline="\n")
test_file.write_text(test_content, encoding="utf-8", newline="\n")

print("PATCH_OK")
print("SOURCE_SHA256=" + sha256(source))
print("TEST_SHA256=" + sha256(test_file))
