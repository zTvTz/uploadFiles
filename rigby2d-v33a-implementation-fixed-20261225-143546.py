from pathlib import Path
import ast
import hashlib
import subprocess
import sys
import traceback

root = Path(r"D:\AIProjects\Rigby2D-Agent")
src = root / "src" / "rigby2d_agent"
tests = root / "tests"
module = src / "model_escalation_handoff.py"
test_file = tests / "test_model_escalation_handoff.py"
report = Path(sys.argv[1])

output = []
created = []

def log(value=""):
    output.append(str(value))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

module_source = r'''
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .model_escalation import ModelEscalationRequest


_SCHEMA = "1.0"
_STATUSES = {"pending", "claimed", "completed", "abandoned"}
_PHASES = {"task_understanding", "planning", "execution"}
_TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\Z")
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class ModelEscalationHandoffError(RuntimeError):
    """Invalid or conflicting durable model-escalation handoff."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _timestamp(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ModelEscalationHandoffError(f"{name} must be non-empty text.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ModelEscalationHandoffError(f"Invalid {name}.") from exc
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
        raise ModelEscalationHandoffError(f"{name} must use UTC.")
    return value


def _nonnegative(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ModelEscalationHandoffError(
            f"{name} must be a non-negative integer."
        )
    return value


def _text(value: Any, name: str, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ModelEscalationHandoffError(f"{name} must be non-empty text.")
    if len(value) > maximum:
        raise ModelEscalationHandoffError(f"{name} is too long.")
    return value


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ModelEscalationHandoffError(
                f"Duplicate JSON field: {key}"
            )
        result[key] = value
    return result


@dataclass(frozen=True, slots=True)
class ModelEscalationHandoff:
    handoff_id: str
    task_id: str
    step_id: str
    plan_revision: int
    source_task_revision: int
    request: ModelEscalationRequest
    phase: str
    revision: int = 0
    status: str = "pending"
    claim_id: str | None = None
    created_at: str = ""
    updated_at: str = ""

    def __post_init__(self):
        _text(self.handoff_id, "handoff_id", 128)
        if not isinstance(self.task_id, str) or not _TASK_ID.fullmatch(self.task_id):
            raise ModelEscalationHandoffError("Invalid task_id.")
        _text(self.step_id, "step_id", 128)
        if self.phase not in _PHASES:
            raise ModelEscalationHandoffError("Invalid phase.")
        if not isinstance(self.request, ModelEscalationRequest):
            raise ModelEscalationHandoffError("Invalid escalation request.")
        if isinstance(self.plan_revision, bool) or not isinstance(
            self.plan_revision, int
        ) or self.plan_revision < 1:
            raise ModelEscalationHandoffError("Invalid plan_revision.")
        _nonnegative(self.source_task_revision, "source_task_revision")
        _nonnegative(self.revision, "revision")
        if self.status not in _STATUSES:
            raise ModelEscalationHandoffError("Invalid handoff status.")
        if self.claim_id is not None:
            _text(self.claim_id, "claim_id", 128)
        if self.status == "pending" and self.claim_id is not None:
            raise ModelEscalationHandoffError(
                "Pending handoff cannot have a claim_id."
            )
        if self.status != "pending" and self.claim_id is None:
            raise ModelEscalationHandoffError(
                "Claimed or terminal handoff requires claim_id."
            )
        if self.created_at:
            _timestamp(self.created_at, "created_at")
        if self.updated_at:
            _timestamp(self.updated_at, "updated_at")

    def to_dict(self) -> dict[str, Any]:
        request = self.request
        return {
            "schema_version": _SCHEMA,
            "handoff_id": self.handoff_id,
            "task_id": self.task_id,
            "step_id": self.step_id,
            "plan_revision": self.plan_revision,
            "source_task_revision": self.source_task_revision,
            "phase": self.phase,
            "request": {
                "reason": request.reason,
                "unresolved_problem": request.unresolved_problem,
                "attempted_approaches": list(request.attempted_approaches),
                "remaining_objective": request.remaining_objective,
                "context_summary": request.context_summary,
            },
            "revision": self.revision,
            "status": self.status,
            "claim_id": self.claim_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]):
        if not isinstance(data, Mapping):
            raise ModelEscalationHandoffError("Record must be a mapping.")
        expected = {
            "schema_version", "handoff_id", "task_id", "step_id",
            "plan_revision", "source_task_revision", "phase", "request",
            "revision", "status", "claim_id", "created_at", "updated_at",
        }
        if set(data) != expected:
            raise ModelEscalationHandoffError("Invalid handoff record fields.")
        if data["schema_version"] != _SCHEMA:
            raise ModelEscalationHandoffError("Unsupported schema version.")
        request_data = data["request"]
        request_fields = {
            "reason", "unresolved_problem", "attempted_approaches",
            "remaining_objective", "context_summary",
        }
        if not isinstance(request_data, dict) or set(request_data) != request_fields:
            raise ModelEscalationHandoffError("Invalid request fields.")
        approaches = request_data["attempted_approaches"]
        if not isinstance(approaches, list):
            raise ModelEscalationHandoffError("Invalid attempted_approaches.")
        request = ModelEscalationRequest(
            reason=request_data["reason"],
            unresolved_problem=request_data["unresolved_problem"],
            attempted_approaches=tuple(approaches),
            remaining_objective=request_data["remaining_objective"],
            context_summary=request_data["context_summary"],
        )
        return cls(
            handoff_id=data["handoff_id"],
            task_id=data["task_id"],
            step_id=data["step_id"],
            plan_revision=data["plan_revision"],
            source_task_revision=data["source_task_revision"],
            phase=data["phase"],
            request=request,
            revision=data["revision"],
            status=data["status"],
            claim_id=data["claim_id"],
            created_at=_timestamp(data["created_at"], "created_at"),
            updated_at=_timestamp(data["updated_at"], "updated_at"),
        )


@contextmanager
def _file_lock(path: Path):
    key = str(path.resolve())
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(key, threading.RLock())

    with lock:
        lock_path = path.with_suffix(path.suffix + ".lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with lock_path.open("a+b") as stream:
            stream.seek(0, os.SEEK_END)
            if stream.tell() == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


class ModelEscalationHandoffStore:
    """Independent atomic JSON store with revision CAS and process locks."""

    def __init__(self, directory: str | Path):
        if not isinstance(directory, (str, Path)):
            raise TypeError("directory must be a path.")
        self.directory = Path(directory).expanduser().resolve()
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, task_id: str, step_id: str) -> Path:
        if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
            raise ModelEscalationHandoffError("Invalid task_id.")
        _text(step_id, "step_id", 128)
        digest = hashlib.sha256(step_id.encode("utf-8")).hexdigest()
        path = (self.directory / f"{task_id}-{digest}.json").resolve()
        if path.parent != self.directory:
            raise ModelEscalationHandoffError("Handoff path escapes directory.")
        return path

    def _read_unlocked(self, path: Path, task_id: str, step_id: str):
        if not path.is_file():
            raise ModelEscalationHandoffError("Handoff not found.")
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw, object_pairs_hook=_unique_pairs)
            record = ModelEscalationHandoff.from_dict(data)
        except ModelEscalationHandoffError:
            raise
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            raise ModelEscalationHandoffError(
                f"Cannot read handoff: {type(exc).__name__}: {exc}"
            ) from exc
        if record.task_id != task_id or record.step_id != step_id:
            raise ModelEscalationHandoffError("Handoff identity mismatch.")
        return record

    def _write_unlocked(self, path: Path, record: ModelEscalationHandoff):
        payload = json.dumps(
            record.to_dict(), ensure_ascii=False, sort_keys=True,
            separators=(",", ":"),
        ) + "\n"
        fd, temporary = tempfile.mkstemp(
            prefix=path.name + ".", suffix=".tmp", dir=str(self.directory)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def create(
        self, *, task_id: str, step_id: str, plan_revision: int,
        source_task_revision: int, request: ModelEscalationRequest,
        phase: str,
    ) -> ModelEscalationHandoff:
        import uuid
        path = self._path(task_id, step_id)
        now = _now()
        record = ModelEscalationHandoff(
            handoff_id=uuid.uuid4().hex,
            task_id=task_id,
            step_id=step_id,
            plan_revision=plan_revision,
            source_task_revision=source_task_revision,
            request=request,
            phase=phase,
            revision=0,
            status="pending",
            claim_id=None,
            created_at=now,
            updated_at=now,
        )
        with _file_lock(path):
            if path.exists():
                raise ModelEscalationHandoffError(
                    "A handoff already exists for this task step and plan revision."
                )
            self._write_unlocked(path, record)
        return record

    def load(self, *, task_id: str, step_id: str) -> ModelEscalationHandoff:
        path = self._path(task_id, step_id)
        with _file_lock(path):
            return self._read_unlocked(path, task_id, step_id)

    def _transition(
        self, *, task_id: str, step_id: str, expected_revision: int,
        expected_status: str, new_status: str, claim_id: str,
    ) -> ModelEscalationHandoff:
        _nonnegative(expected_revision, "expected_revision")
        _text(claim_id, "claim_id", 128)
        path = self._path(task_id, step_id)
        with _file_lock(path):
            current = self._read_unlocked(path, task_id, step_id)
            if current.revision != expected_revision:
                raise ModelEscalationHandoffError("Stale handoff revision.")
            if current.status != expected_status:
                raise ModelEscalationHandoffError(
                    f"Invalid transition from {current.status}."
                )
            if current.status == "claimed" and current.claim_id != claim_id:
                raise ModelEscalationHandoffError("Claim owner mismatch.")
            updated = replace(
                current,
                revision=current.revision + 1,
                status=new_status,
                claim_id=claim_id,
                updated_at=_now(),
            )
            self._write_unlocked(path, updated)
            return updated

    def claim(
        self, *, task_id: str, step_id: str,
        expected_revision: int, claim_id: str,
    ) -> ModelEscalationHandoff:
        return self._transition(
            task_id=task_id, step_id=step_id,
            expected_revision=expected_revision,
            expected_status="pending", new_status="claimed",
            claim_id=claim_id,
        )

    def complete(
        self, *, task_id: str, step_id: str,
        expected_revision: int, claim_id: str,
    ) -> ModelEscalationHandoff:
        return self._transition(
            task_id=task_id, step_id=step_id,
            expected_revision=expected_revision,
            expected_status="claimed", new_status="completed",
            claim_id=claim_id,
        )

    def abandon(
        self, *, task_id: str, step_id: str,
        expected_revision: int, claim_id: str,
    ) -> ModelEscalationHandoff:
        return self._transition(
            task_id=task_id, step_id=step_id,
            expected_revision=expected_revision,
            expected_status="claimed", new_status="abandoned",
            claim_id=claim_id,
        )
'''

test_source = r'''
from concurrent.futures import ThreadPoolExecutor

import pytest

from rigby2d_agent.model_escalation import ModelEscalationRequest
from rigby2d_agent.model_escalation_handoff import (
    ModelEscalationHandoffError,
    ModelEscalationHandoffStore,
)


def request():
    return ModelEscalationRequest(
        reason="insufficient_progress",
        unresolved_problem="The local model cannot resolve the dependency.",
        attempted_approaches=("Checked the project structure.",),
        remaining_objective="Complete the pending implementation step.",
        context_summary="Earlier completed steps must remain untouched.",
    )


def create(store):
    return store.create(
        task_id="task-v33",
        step_id="step-alpha",
        plan_revision=1,
        source_task_revision=12,
        request=request(),
        phase="execution",
    )


def test_handoff_round_trip_survives_store_recreation(tmp_path):
    first = ModelEscalationHandoffStore(tmp_path)
    original = create(first)

    second = ModelEscalationHandoffStore(tmp_path)
    loaded = second.load(task_id="task-v33", step_id="step-alpha")

    assert loaded == original
    assert loaded.request.context_summary == (
        "Earlier completed steps must remain untouched."
    )


def test_handoff_rejects_duplicate_creation(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)

    with pytest.raises(ModelEscalationHandoffError):
        create(store)


def test_handoff_claim_complete_state_machine(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)

    claimed = store.claim(
        task_id="task-v33", step_id="step-alpha",
        expected_revision=0, claim_id="worker-a",
    )
    assert claimed.status == "claimed"
    assert claimed.revision == 1

    completed = store.complete(
        task_id="task-v33", step_id="step-alpha",
        expected_revision=1, claim_id="worker-a",
    )
    assert completed.status == "completed"
    assert completed.revision == 2


def test_handoff_rejects_wrong_claim_owner(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)
    store.claim(
        task_id="task-v33", step_id="step-alpha",
        expected_revision=0, claim_id="worker-a",
    )

    with pytest.raises(ModelEscalationHandoffError):
        store.complete(
            task_id="task-v33", step_id="step-alpha",
            expected_revision=1, claim_id="worker-b",
        )


def test_handoff_rejects_stale_revision(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)
    store.claim(
        task_id="task-v33", step_id="step-alpha",
        expected_revision=0, claim_id="worker-a",
    )

    with pytest.raises(ModelEscalationHandoffError):
        store.complete(
            task_id="task-v33", step_id="step-alpha",
            expected_revision=0, claim_id="worker-a",
        )


def test_handoff_concurrent_claim_has_single_winner(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)

    def attempt(claim_id):
        try:
            return store.claim(
                task_id="task-v33", step_id="step-alpha",
                expected_revision=0, claim_id=claim_id,
            )
        except ModelEscalationHandoffError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ("worker-a", "worker-b")))

    winners = [item for item in results if item is not None]
    assert len(winners) == 1
    assert winners[0].status == "claimed"
    assert store.load(
        task_id="task-v33", step_id="step-alpha"
    ).revision == 1


def test_handoff_rejects_unknown_schema_fields(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)
    path = next(tmp_path.glob("task-v33-*.json"))
    import json
    data = json.loads(path.read_text(encoding="utf-8"))
    data["unexpected"] = True
    path.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(ModelEscalationHandoffError):
        store.load(task_id="task-v33", step_id="step-alpha")


def test_handoff_rejects_corrupt_json(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)
    path = next(tmp_path.glob("task-v33-*.json"))
    path.write_text('{"schema_version":', encoding="utf-8")

    with pytest.raises(ModelEscalationHandoffError):
        store.load(task_id="task-v33", step_id="step-alpha")


def test_handoff_abandon_is_terminal(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)
    store.claim(
        task_id="task-v33", step_id="step-alpha",
        expected_revision=0, claim_id="worker-a",
    )
    abandoned = store.abandon(
        task_id="task-v33", step_id="step-alpha",
        expected_revision=1, claim_id="worker-a",
    )
    assert abandoned.status == "abandoned"

    with pytest.raises(ModelEscalationHandoffError):
        store.claim(
            task_id="task-v33", step_id="step-alpha",
            expected_revision=2, claim_id="worker-b",
        )
'''

try:
    if not src.is_dir() or not tests.is_dir():
        raise RuntimeError("Project source or tests directory not found.")

    if module.exists() or test_file.exists():
        raise RuntimeError(
            "Target file already exists; refusing to overwrite."
        )

    for path, content in ((module, module_source), (test_file, test_source)):
        ast.parse(content, filename=str(path))
        path.write_text(content.lstrip(), encoding="utf-8", newline="\n")
        created.append(path)
        log(f"CREATED: {path.relative_to(root)}")
        log(f"SHA256: {sha(path)}")

    log("AST: PASS")

    env = dict(__import__("os").environ)
    env["PYTHONPATH"] = str(root / "src") + __import__("os").pathsep + env.get("PYTHONPATH", "")

    commands = [
        [sys.executable, "-m", "pytest", "-q",
         "tests/test_model_escalation_handoff.py"],
        [sys.executable, "-m", "pytest", "-q"],
        ["git", "diff", "--check"],
    ]

    for command in commands:
        log("\nCOMMAND: " + " ".join(command))
        result = subprocess.run(
            command, cwd=root, env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        log(result.stdout.rstrip())
        log(f"EXIT_CODE: {result.returncode}")
        if result.returncode != 0:
            raise RuntimeError("Validation command failed.")

    log("\nRESULT: V3.3-A IMPLEMENTATION PASS")
    log("TaskState and ExecutionController were not modified.")
    log("No Git staging, commit, reset, or cleanup was performed.")

except Exception:
    log("\nRESULT: FAILED; rolling back newly created files.")
    log(traceback.format_exc())
    for path in reversed(created):
        try:
            if path.exists():
                path.unlink()
                log(f"ROLLED_BACK: {path}")
        except Exception as exc:
            log(f"ROLLBACK_ERROR: {path}: {exc}")

finally:
    report.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(f"REPORT: {report}")
    print(f"REPORT_BYTES: {report.stat().st_size}")


def os_pathsep():
    import os
    return os.pathsep
