from pathlib import Path
import ast
import hashlib
import json
import shutil
import subprocess
import sys
import traceback

project = Path(r"D:\AIProjects\Rigby2D-Agent")
output = Path(r"D:\杂物\uploadFiles")
source_path = project / "src/rigby2d_agent/model_escalation_handoff.py"
test_path = project / "tests/test_model_escalation_handoff.py"
backup = output / "rigby2d-v33b-backup-20261226-143838-973"
report = output / "rigby2d-v33b-implementation-20261226-143838-973.txt"

expected_source = "7664C6215F89884CDAFB067574E322B99B5F3B78E950ADF14EC71736908CA537"
expected_tests = "87DAFC0CA2836B8DE66CECC4FB073389971BC9512304E8421898F23B59241811"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one match, got {count}")
    return text.replace(old, new, 1)

def method_replace(text, start, end, replacement, label):
    a = text.find(start)
    if a < 0:
        raise RuntimeError(f"{label}: start anchor missing")
    b = text.find(end, a + len(start))
    if b < 0:
        raise RuntimeError(f"{label}: end anchor missing")
    if text.find(start, a + len(start)) >= 0:
        raise RuntimeError(f"{label}: duplicate start anchor")
    return text[:a] + replacement + text[b:]

def run(args):
    p = subprocess.run(
        args, cwd=str(project), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    return p.returncode, p.stdout

lines = []
changed = False
backup_created = False

try:
    if sha(source_path) != expected_source:
        raise RuntimeError("Source baseline SHA256 mismatch.")
    if sha(test_path) != expected_tests:
        raise RuntimeError("Test baseline SHA256 mismatch.")

    src = source_path.read_text(encoding="utf-8")
    test = test_path.read_text(encoding="utf-8")

    # 1. Extend the immutable record with lease and fencing metadata.
    src = replace_once(
        src,
        '    claim_id: str | None = None\n    created_at: str = ""',
        '    claim_id: str | None = None\n'
        '    claim_expires_at: str | None = None\n'
        '    fencing_token: int = 0\n'
        '    schema_version: str = "1.1"\n'
        '    created_at: str = ""',
        "dataclass fields"
    )

    src = replace_once(
        src,
        '        if self.status != "pending" and self.claim_id is None:\n'
        '            raise ModelEscalationHandoffError(\n'
        '                "Claimed or terminal handoff requires claim_id."\n'
        '            )\n',
        '        if self.status != "pending" and self.claim_id is None:\n'
        '            raise ModelEscalationHandoffError(\n'
        '                "Claimed or terminal handoff requires claim_id."\n'
        '            )\n'
        '        if self.schema_version not in {"1.0", "1.1"}:\n'
        '            raise ModelEscalationHandoffError("Unsupported schema version.")\n'
        '        _nonnegative(self.fencing_token, "fencing_token")\n'
        '        if self.schema_version == "1.1":\n'
        '            if self.status == "claimed" and self.claim_expires_at is None:\n'
        '                raise ModelEscalationHandoffError("Claim lease is required.")\n'
        '            if self.status == "pending" and self.claim_expires_at is not None:\n'
        '                raise ModelEscalationHandoffError("Pending handoff cannot have a lease.")\n'
        '        if self.claim_expires_at is not None:\n'
        '            _timestamp(self.claim_expires_at, "claim_expires_at")\n',
        "record validation"
    )

    # 2. Replace serialization methods, retaining strict 1.0 compatibility.
    start = '    def to_dict(self) -> dict[str, Any]:'
    end = '    @classmethod\n    def from_dict'
    new_to_dict = '''    def to_dict(self) -> dict[str, Any]:
        request = self.request
        data = {
            "schema_version": self.schema_version,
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
        if self.schema_version == "1.1":
            data["claim_expires_at"] = self.claim_expires_at
            data["fencing_token"] = self.fencing_token
        return data

'''
    src = method_replace(src, start, end, new_to_dict, "to_dict")

    start = '    @classmethod\n    def from_dict'
    end = '\n\n\n@contextmanager'
    new_from_dict = '''    @classmethod
    def from_dict(cls, data: Mapping[str, Any]):
        if not isinstance(data, Mapping):
            raise ModelEscalationHandoffError("Record must be a mapping.")

        schema = data.get("schema_version")
        common = {
            "schema_version", "handoff_id", "task_id", "step_id",
            "plan_revision", "source_task_revision", "phase", "request",
            "revision", "status", "claim_id", "created_at", "updated_at",
        }
        if schema == "1.0":
            expected = common
            lease_expiry = None
            fencing_token = 0
        elif schema == "1.1":
            expected = common | {"claim_expires_at", "fencing_token"}
            lease_expiry = data.get("claim_expires_at")
            fencing_token = data.get("fencing_token")
        else:
            raise ModelEscalationHandoffError("Unsupported schema version.")

        if set(data) != expected:
            raise ModelEscalationHandoffError("Invalid handoff record fields.")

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
            claim_expires_at=lease_expiry,
            fencing_token=fencing_token,
            schema_version=schema,
            created_at=_timestamp(data["created_at"], "created_at"),
            updated_at=_timestamp(data["updated_at"], "updated_at"),
        )
'''
    src = method_replace(src, start, end, new_from_dict, "from_dict")

    # 3. Inject a deterministic UTC clock and validated lease duration.
    src = replace_once(
        src,
        '    def __init__(self, directory: str | Path):\n'
        '        if not isinstance(directory, (str, Path)):\n'
        '            raise TypeError("directory must be a path.")\n'
        '        self.directory = Path(directory).expanduser().resolve()\n'
        '        self.directory.mkdir(parents=True, exist_ok=True)\n',
        '    def __init__(self, directory: str | Path, *, clock=None, lease_seconds: int = 60):\n'
        '        if not isinstance(directory, (str, Path)):\n'
        '            raise TypeError("directory must be a path.")\n'
        '        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int) or not 5 <= lease_seconds <= 3600:\n'
        '            raise ValueError("lease_seconds must be between 5 and 3600.")\n'
        '        self.directory = Path(directory).expanduser().resolve()\n'
        '        self.directory.mkdir(parents=True, exist_ok=True)\n'
        '        self._clock = clock or (lambda: datetime.now(timezone.utc))\n'
        '        self.lease_seconds = lease_seconds\n'
        '\n'
        '    def _now(self) -> datetime:\n'
        '        value = self._clock()\n'
        '        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() != timezone.utc.utcoffset(value):\n'
        '            raise ModelEscalationHandoffError("Clock must return an aware UTC datetime.")\n'
        '        return value.astimezone(timezone.utc)\n'
        '\n'
        '    def _now_text(self) -> str:\n'
        '        return self._now().isoformat()\n',
        "store constructor"
    )

    src = replace_once(src, '        now = _now()\n', '        now = self._now_text()\n', "create clock")
    src = replace_once(
        src,
        '            updated_at=now,\n'
        '        )\n'
        '        with _file_lock(path):',
        '            updated_at=now,\n'
        '            schema_version="1.1",\n'
        '        )\n'
        '        with _file_lock(path):',
        "new records use schema 1.1"
    )

    # 4. Replace state transitions with lease- and fencing-aware operations.
    start = '    def _transition('
    replacement = '''    def _owned_claim(
        self, current: ModelEscalationHandoff, *,
        expected_revision: int, claim_id: str, fencing_token: int,
    ) -> None:
        _nonnegative(expected_revision, "expected_revision")
        _text(claim_id, "claim_id", 128)
        _nonnegative(fencing_token, "fencing_token")
        if current.revision != expected_revision:
            raise ModelEscalationHandoffError("Stale handoff revision.")
        if current.status != "claimed":
            raise ModelEscalationHandoffError("Handoff is not claimed.")
        if current.schema_version != "1.1" or current.claim_expires_at is None:
            raise ModelEscalationHandoffError("Legacy claimed handoff requires manual intervention.")
        if current.claim_id != claim_id:
            raise ModelEscalationHandoffError("Claim owner mismatch.")
        if current.fencing_token != fencing_token:
            raise ModelEscalationHandoffError("Stale fencing token.")
        expiry = datetime.fromisoformat(current.claim_expires_at.replace("Z", "+00:00"))
        if self._now() >= expiry:
            raise ModelEscalationHandoffError("Claim lease has expired.")

    def claim(
        self, *, task_id: str, step_id: str, plan_revision: int,
        expected_revision: int, claim_id: str,
    ) -> ModelEscalationHandoff:
        _nonnegative(expected_revision, "expected_revision")
        _text(claim_id, "claim_id", 128)
        path = self._path(task_id, step_id, plan_revision)
        with _file_lock(path):
            current = self._read_unlocked(path, task_id, step_id)
            if current.revision != expected_revision:
                raise ModelEscalationHandoffError("Stale handoff revision.")
            if current.status != "pending":
                raise ModelEscalationHandoffError("Only pending handoffs can be claimed.")
            now = self._now()
            updated = replace(
                current,
                revision=current.revision + 1,
                status="claimed",
                claim_id=claim_id,
                claim_expires_at=(now + timedelta(seconds=self.lease_seconds)).isoformat(),
                fencing_token=current.fencing_token + 1,
                schema_version="1.1",
                updated_at=now.isoformat(),
            )
            self._write_unlocked(path, updated)
            return updated

    def renew_claim(
        self, *, task_id: str, step_id: str, plan_revision: int,
        expected_revision: int, claim_id: str, fencing_token: int,
    ) -> ModelEscalationHandoff:
        path = self._path(task_id, step_id, plan_revision)
        with _file_lock(path):
            current = self._read_unlocked(path, task_id, step_id)
            self._owned_claim(
                current, expected_revision=expected_revision,
                claim_id=claim_id, fencing_token=fencing_token,
            )
            now = self._now()
            updated = replace(
                current,
                revision=current.revision + 1,
                claim_expires_at=(now + timedelta(seconds=self.lease_seconds)).isoformat(),
                updated_at=now.isoformat(),
            )
            self._write_unlocked(path, updated)
            return updated

    def reclaim_expired(
        self, *, task_id: str, step_id: str, plan_revision: int,
        expected_revision: int, claim_id: str,
    ) -> ModelEscalationHandoff:
        _nonnegative(expected_revision, "expected_revision")
        _text(claim_id, "claim_id", 128)
        path = self._path(task_id, step_id, plan_revision)
        with _file_lock(path):
            current = self._read_unlocked(path, task_id, step_id)
            if current.revision != expected_revision:
                raise ModelEscalationHandoffError("Stale handoff revision.")
            if current.status != "claimed":
                raise ModelEscalationHandoffError("Only claimed handoffs can be reclaimed.")
            if current.schema_version != "1.1" or current.claim_expires_at is None:
                raise ModelEscalationHandoffError("Legacy claimed handoff requires manual intervention.")
            now = self._now()
            expiry = datetime.fromisoformat(current.claim_expires_at.replace("Z", "+00:00"))
            if now < expiry:
                raise ModelEscalationHandoffError("Claim lease has not expired.")
            updated = replace(
                current,
                revision=current.revision + 1,
                claim_id=claim_id,
                claim_expires_at=(now + timedelta(seconds=self.lease_seconds)).isoformat(),
                fencing_token=current.fencing_token + 1,
                updated_at=now.isoformat(),
            )
            self._write_unlocked(path, updated)
            return updated

    def complete(
        self, *, task_id: str, step_id: str, plan_revision: int,
        expected_revision: int, claim_id: str, fencing_token: int,
    ) -> ModelEscalationHandoff:
        return self._finish(
            task_id=task_id, step_id=step_id, plan_revision=plan_revision,
            expected_revision=expected_revision, claim_id=claim_id,
            fencing_token=fencing_token, status="completed",
        )

    def abandon(
        self, *, task_id: str, step_id: str, plan_revision: int,
        expected_revision: int, claim_id: str, fencing_token: int,
    ) -> ModelEscalationHandoff:
        return self._finish(
            task_id=task_id, step_id=step_id, plan_revision=plan_revision,
            expected_revision=expected_revision, claim_id=claim_id,
            fencing_token=fencing_token, status="abandoned",
        )

    def _finish(
        self, *, task_id: str, step_id: str, plan_revision: int,
        expected_revision: int, claim_id: str, fencing_token: int,
        status: str,
    ) -> ModelEscalationHandoff:
        path = self._path(task_id, step_id, plan_revision)
        with _file_lock(path):
            current = self._read_unlocked(path, task_id, step_id)
            self._owned_claim(
                current, expected_revision=expected_revision,
                claim_id=claim_id, fencing_token=fencing_token,
            )
            updated = replace(
                current,
                revision=current.revision + 1,
                status=status,
                updated_at=self._now_text(),
            )
            self._write_unlocked(path, updated)
            return updated
'''
    src = method_replace(src, start, '', replacement, "lease state machine")

    # 5. Update existing tests to pass the fencing token.
    test = replace_once(
        test,
        '    completed = store.complete(\n'
        '        task_id="task-v33", step_id="step-alpha", plan_revision=1,\n'
        '        expected_revision=1, claim_id="worker-a",\n',
        '    completed = store.complete(\n'
        '        task_id="task-v33", step_id="step-alpha", plan_revision=1,\n'
        '        expected_revision=1, claim_id="worker-a", fencing_token=claimed.fencing_token,\n',
        "complete test token"
    )
    test = replace_once(
        test,
        '            expected_revision=1, claim_id="worker-b",\n',
        '            expected_revision=1, claim_id="worker-b", fencing_token=1,\n',
        "wrong owner test token"
    )
    test = replace_once(
        test,
        '            expected_revision=0, claim_id="worker-a",\n',
        '            expected_revision=0, claim_id="worker-a", fencing_token=1,\n',
        "stale revision test token"
    )
    test = replace_once(
        test,
        '    store.claim(\n'
        '        task_id="task-v33", step_id="step-alpha", plan_revision=1,\n'
        '        expected_revision=0, claim_id="worker-a",\n'
        '    )\n'
        '    abandoned = store.abandon(\n'
        '        task_id="task-v33", step_id="step-alpha", plan_revision=1,\n'
        '        expected_revision=1, claim_id="worker-a",\n',
        '    claimed = store.claim(\n'
        '        task_id="task-v33", step_id="step-alpha", plan_revision=1,\n'
        '        expected_revision=0, claim_id="worker-a",\n'
        '    )\n'
        '    abandoned = store.abandon(\n'
        '        task_id="task-v33", step_id="step-alpha", plan_revision=1,\n'
        '        expected_revision=1, claim_id="worker-a", fencing_token=claimed.fencing_token,\n',
        "abandon test token"
    )

    # Add deterministic clock and lease/reclaim/fencing/legacy tests.
    test += '''

from datetime import datetime, timedelta, timezone
import json


class FakeClock:
    def __init__(self):
        self.value = datetime(2030, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += timedelta(seconds=seconds)


def test_lease_renewal_extends_expiry(tmp_path):
    clock = FakeClock()
    store = ModelEscalationHandoffStore(tmp_path, clock=clock, lease_seconds=10)
    create(store)
    claimed = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    renewed = store.renew_claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-a",
        fencing_token=claimed.fencing_token,
    )
    assert renewed.revision == 2
    assert renewed.fencing_token == claimed.fencing_token
    assert renewed.claim_expires_at > claimed.claim_expires_at


def test_expired_claim_can_be_reclaimed_with_new_fencing_token(tmp_path):
    clock = FakeClock()
    store = ModelEscalationHandoffStore(tmp_path, clock=clock, lease_seconds=5)
    create(store)
    first = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    clock.advance(6)
    second = store.reclaim_expired(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-b",
    )
    assert second.claim_id == "worker-b"
    assert second.fencing_token == first.fencing_token + 1
    assert second.revision == 2


def test_old_worker_is_fenced_after_reclaim(tmp_path):
    clock = FakeClock()
    store = ModelEscalationHandoffStore(tmp_path, clock=clock, lease_seconds=5)
    create(store)
    first = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    clock.advance(6)
    second = store.reclaim_expired(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-b",
    )
    with pytest.raises(ModelEscalationHandoffError):
        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=2, claim_id="worker-a",
            fencing_token=first.fencing_token,
        )
    completed = store.complete(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=2, claim_id="worker-b",
        fencing_token=second.fencing_token,
    )
    assert completed.status == "completed"


@pytest.mark.parametrize("operation", ["complete", "abandon"])
def test_expired_owner_cannot_finish_before_reclaim(tmp_path, operation):
    clock = FakeClock()
    store = ModelEscalationHandoffStore(tmp_path, clock=clock, lease_seconds=5)
    create(store)
    claimed = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    clock.advance(6)
    before = store.load(task_id="task-v33", step_id="step-alpha")
    with pytest.raises(ModelEscalationHandoffError):
        getattr(store, operation)(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-a",
            fencing_token=claimed.fencing_token,
        )
    after = store.load(task_id="task-v33", step_id="step-alpha")
    assert after == before


def test_reclaim_rejects_unexpired_lease(tmp_path):
    clock = FakeClock()
    store = ModelEscalationHandoffStore(tmp_path, clock=clock, lease_seconds=10)
    create(store)
    store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    with pytest.raises(ModelEscalationHandoffError):
        store.reclaim_expired(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-b",
        )


def test_legacy_v10_pending_record_can_be_claimed(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    original = create(store)
    path = next(tmp_path.glob("task-v33-*.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["schema_version"] = "1.0"
    data.pop("claim_expires_at", None)
    data.pop("fencing_token", None)
    path.write_text(json.dumps(data), encoding="utf-8")
    legacy = store.load(task_id="task-v33", step_id="step-alpha")
    assert legacy.schema_version == "1.0"
    claimed = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    assert claimed.schema_version == "1.1"
    assert claimed.fencing_token == 1


def test_legacy_v10_claimed_record_requires_manual_intervention(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)
    store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    path = next(tmp_path.glob("task-v33-*.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["schema_version"] = "1.0"
    data.pop("claim_expires_at", None)
    data.pop("fencing_token", None)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ModelEscalationHandoffError):
        store.reclaim_expired(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-b",
        )


@pytest.mark.parametrize("seconds", [True, 0, 4, 3601, -1])
def test_invalid_lease_duration_is_rejected(tmp_path, seconds):
    with pytest.raises(ValueError):
        ModelEscalationHandoffStore(tmp_path, lease_seconds=seconds)
'''

    ast.parse(src)
    ast.parse(test)

    # Verify the existing API usages in the modified test suite are migrated.
    if 'expected_revision=1, claim_id="worker-a",\n    )\n    assert abandoned' in test:
        raise RuntimeError("Abandon test was not migrated to fencing token API.")

    # Create verified backup before touching either project file.
    backup.mkdir(parents=True)
    shutil.copy2(source_path, backup / source_path.name)
    shutil.copy2(test_path, backup / test_path.name)
    if sha(backup / source_path.name) != expected_source:
        raise RuntimeError("Source backup verification failed.")
    if sha(backup / test_path.name) != expected_tests:
        raise RuntimeError("Test backup verification failed.")
    backup_created = True

    # Atomic per-file writes. If either write or any test fails, restore both.
    for path, content in (
        (source_path, src),
        (test_path, test),
    ):
        temp = path.with_suffix(path.suffix + ".v33b.tmp")
        temp.write_text(content, encoding="utf-8", newline="\n")
        if temp.read_text(encoding="utf-8") != content:
            raise RuntimeError(f"Temporary write verification failed: {path}")
        temp.replace(path)
    changed = True

    lines.append("SOURCE SHA256: " + sha(source_path))
    lines.append("TEST SHA256: " + sha(test_path))
    lines.append("BACKUP: " + str(backup))
    lines.append("")

    code, out = run([
        sys.executable, "-m", "pytest", "-q",
        "tests/test_model_escalation_handoff.py"
    ])
    lines.append("=== TARGETED TESTS ===")
    lines.append(out)
    if code:
        raise RuntimeError("Targeted tests failed.")

    code, out = run([sys.executable, "-m", "pytest", "-q"])
    lines.append("=== FULL TEST SUITE ===")
    lines.append(out)
    if code:
        raise RuntimeError("Full test suite failed.")

    code, out = run([
        sys.executable, "-c",
        "import ast,pathlib; "
        "p=pathlib.Path('src/rigby2d_agent/model_escalation_handoff.py'); "
        "ast.parse(p.read_text(encoding='utf-8')); "
        "p=pathlib.Path('tests/test_model_escalation_handoff.py'); "
        "ast.parse(p.read_text(encoding='utf-8')); print('AST PASS')"
    ])
    lines.append("=== AST ===")
    lines.append(out)
    if code:
        raise RuntimeError("AST validation failed.")

    code, out = run(["git", "diff", "--check"])
    lines.append("=== GIT DIFF CHECK ===")
    lines.append(out)
    lines.append("EXIT CODE: " + str(code))
    if code:
        raise RuntimeError("git diff --check failed.")

    lines.append("RESULT: V3.3-B IMPLEMENTATION AND TESTS PASSED.")
    lines.append("ROLLBACK: NOT REQUIRED.")

except Exception as exc:
    lines.append("FAILURE: " + repr(exc))
    lines.append(traceback.format_exc())
    if backup_created:
        try:
            shutil.copy2(backup / source_path.name, source_path)
            shutil.copy2(backup / test_path.name, test_path)
            lines.append("ROLLBACK: RESTORED BOTH FILES.")
            lines.append("RESTORED SOURCE SHA256: " + sha(source_path))
            lines.append("RESTORED TEST SHA256: " + sha(test_path))
            if sha(source_path) != expected_source or sha(test_path) != expected_tests:
                lines.append("CRITICAL: RESTORE HASH MISMATCH.")
        except Exception:
            lines.append("CRITICAL ROLLBACK FAILURE:")
            lines.append(traceback.format_exc())
    else:
        lines.append("No project source was modified before backup.")

finally:
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print("REPORT:", report)

if any(line.startswith("FAILURE:") for line in lines):
    sys.exit(1)
