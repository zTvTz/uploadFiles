from pathlib import Path
import hashlib
import os
import re
import shutil
import subprocess
import sys
import traceback
import ast
from datetime import datetime, timezone, timedelta

project = Path(r"D:\AIProjects\Rigby2D-Agent")
out = Path(r"D:\杂物\uploadFiles")
module = project / "src/rigby2d_agent/model_escalation_handoff.py"
tests = project / "tests/test_model_escalation_handoff.py"
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
backup = out / f"v33b-backup-{stamp}"
report = out / f"rigby2d-v33b-implementation-{stamp}.txt"

EXPECTED = {
    module: "7664C6215F89884CDAFB067574E322B99B5F3B78E950ADF14EC71736908CA537",
    tests: "87DAFC0CA2836B8DE66CECC4FB073389971BC9512304E8421898F23B59241811",
}

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest().upper()

def replace_once(text, old, new, label):
    n = text.count(old)
    if n != 1:
        raise RuntimeError(f"{label}: expected exactly 1 match, found {n}")
    return text.replace(old, new, 1)

def atomic_write(path, text):
    temp = path.with_name(path.name + ".v33b.tmp")
    try:
        temp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()

def run(args):
    p = subprocess.run(
        args, cwd=project, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    return p.returncode, p.stdout

lines = []
changed = []
rolled_back = False

try:
    for p, expected in EXPECTED.items():
        actual = sha(p)
        lines.append(f"PRECHECK {p.name}: {actual}")
        if actual != expected:
            raise RuntimeError(
                f"Source changed since inspection: {p.name}; expected {expected}, got {actual}"
            )

    src = module.read_text(encoding="utf-8")
    test_src = tests.read_text(encoding="utf-8")

    # Dataclass: schema 1.1 lease fields and persisted fencing counter.
    src = replace_once(
        src,
        '    updated_at: str = ""\n',
        '    updated_at: str = ""\n'
        '    claim_expires_at: str | None = None\n'
        '    fencing_token: int = 0\n'
        '    schema_version: str = "1.1"\n',
        "dataclass fields"
    )

    src = replace_once(
        src,
        '        if self.created_at:\n',
        '        if self.schema_version not in {"1.0", "1.1"}:\n'
        '            raise ModelEscalationHandoffError("Unsupported schema version.")\n'
        '        _nonnegative(self.fencing_token, "fencing_token")\n'
        '        if self.claim_expires_at is not None:\n'
        '            _timestamp(self.claim_expires_at, "claim_expires_at")\n'
        '        if self.status == "pending" and (self.claim_expires_at is not None or self.fencing_token != 0):\n'
        '            raise ModelEscalationHandoffError("Pending handoff cannot have a lease.")\n'
        '        if self.status == "claimed" and self.schema_version == "1.1":\n'
        '            if self.claim_expires_at is None or self.fencing_token < 1:\n'
        '                raise ModelEscalationHandoffError("Claimed handoff requires a valid lease and fencing token.")\n'
        '        if self.status in {"completed", "abandoned"} and self.claim_expires_at is not None:\n'
        '            raise ModelEscalationHandoffError("Terminal handoff cannot retain a lease.")\n'
        '        if self.created_at:\n',
        "record validation"
    )

    src = replace_once(
        src,
        '            "schema_version": _SCHEMA,\n',
        '            "schema_version": self.schema_version,\n',
        "serialized schema version"
    )
    src = replace_once(
        src,
        '            "updated_at": self.updated_at,\n',
        '            "updated_at": self.updated_at,\n'
        '            **({"claim_expires_at": self.claim_expires_at, "fencing_token": self.fencing_token} if self.schema_version == "1.1" else {}),\n',
        "serialized lease fields"
    )

    old_expected = '''        expected = {
            "schema_version", "handoff_id", "task_id", "step_id",
            "plan_revision", "source_task_revision", "phase", "request",
            "revision", "status", "claim_id", "created_at", "updated_at",
        }
        if set(data) != expected:
            raise ModelEscalationHandoffError("Invalid handoff record fields.")
        if data["schema_version"] != _SCHEMA:
            raise ModelEscalationHandoffError("Unsupported schema version.")
'''
    new_expected = '''        base_fields = {
            "schema_version", "handoff_id", "task_id", "step_id",
            "plan_revision", "source_task_revision", "phase", "request",
            "revision", "status", "claim_id", "created_at", "updated_at",
        }
        version = data.get("schema_version")
        if version == "1.0":
            expected = base_fields
        elif version == "1.1":
            expected = base_fields | {"claim_expires_at", "fencing_token"}
        else:
            raise ModelEscalationHandoffError("Unsupported schema version.")
        if set(data) != expected:
            raise ModelEscalationHandoffError("Invalid handoff record fields.")
'''
    src = replace_once(src, old_expected, new_expected, "schema reader")

    src = replace_once(
        src,
        '            updated_at=_timestamp(data["updated_at"], "updated_at"),\n',
        '            updated_at=_timestamp(data["updated_at"], "updated_at"),\n'
        '            claim_expires_at=(None if version == "1.0" else (None if data["claim_expires_at"] is None else _timestamp(data["claim_expires_at"], "claim_expires_at"))),\n'
        '            fencing_token=(0 if version == "1.0" else _nonnegative(data["fencing_token"], "fencing_token")),\n'
        '            schema_version=version,\n',
        "schema reader fields"
    )

    # Inject a clock to make lease expiry deterministic in tests.
    src = replace_once(
        src,
        '    def __init__(self, directory: str | Path):\n',
        '    def __init__(self, directory: str | Path, *, clock=None):\n',
        "store constructor signature"
    )
    src = replace_once(
        src,
        '        self.directory.mkdir(parents=True, exist_ok=True)\n',
        '        self.directory.mkdir(parents=True, exist_ok=True)\n'
        '        self._clock = clock or (lambda: datetime.now(timezone.utc))\n'
        '\n'
        '    def _now(self) -> str:\n'
        '        value = self._clock()\n'
        '        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() != timedelta(0):\n'
        '            raise ModelEscalationHandoffError("Clock must return an aware UTC datetime.")\n'
        '        return value.astimezone(timezone.utc).isoformat()\n'
        '\n'
        '    @staticmethod\n'
        '    def _lease_seconds(value: int) -> int:\n'
        '        if isinstance(value, bool) or not isinstance(value, int) or not 5 <= value <= 3600:\n'
        '            raise ModelEscalationHandoffError("lease_seconds must be between 5 and 3600.")\n'
        '        return value\n',
        "clock and lease validation"
    )

    src = replace_once(src, '        now = _now()\n', '        now = self._now()\n', "create timestamp")

    # Replace transition and public state methods with fenced lease operations.
    marker = '    def _transition(\n'
    if src.count(marker) != 1:
        raise RuntimeError("Transition block anchor mismatch.")
    src = src[:src.index(marker)] + '''    def _owned_claim(
        self, current: ModelEscalationHandoff, *,
        expected_revision: int, claim_id: str, fencing_token: int,
    ) -> None:
        _nonnegative(expected_revision, "expected_revision")
        _text(claim_id, "claim_id", 128)
        _nonnegative(fencing_token, "fencing_token")
        if current.revision != expected_revision:
            raise ModelEscalationHandoffError("Stale handoff revision.")
        if current.status != "claimed":
            raise ModelEscalationHandoffError(
                f"Invalid transition from {current.status}."
            )
        if current.schema_version != "1.1":
            raise ModelEscalationHandoffError(
                "Legacy claimed handoff requires manual intervention."
            )
        if current.claim_id != claim_id:
            raise ModelEscalationHandoffError("Claim owner mismatch.")
        if current.fencing_token != fencing_token:
            raise ModelEscalationHandoffError("Stale fencing token.")
        if current.claim_expires_at is None:
            raise ModelEscalationHandoffError("Claim lease is missing.")
        expiry = datetime.fromisoformat(
            current.claim_expires_at.replace("Z", "+00:00")
        )
        now = datetime.fromisoformat(self._now())
        if expiry <= now:
            raise ModelEscalationHandoffError("Claim lease has expired.")

    def claim(
        self, *, task_id: str, step_id: str, plan_revision: int,
        expected_revision: int, claim_id: str, lease_seconds: int = 60,
    ) -> ModelEscalationHandoff:
        _nonnegative(expected_revision, "expected_revision")
        _text(claim_id, "claim_id", 128)
        lease_seconds = self._lease_seconds(lease_seconds)
        path = self._path(task_id, step_id, plan_revision)
        with _file_lock(path):
            current = self._read_unlocked(path, task_id, step_id)
            if current.revision != expected_revision:
                raise ModelEscalationHandoffError("Stale handoff revision.")
            if current.status != "pending":
                raise ModelEscalationHandoffError(
                    f"Invalid transition from {current.status}."
                )
            now = datetime.fromisoformat(self._now())
            updated = replace(
                current, revision=current.revision + 1,
                status="claimed", claim_id=claim_id,
                claim_expires_at=(now + timedelta(seconds=lease_seconds)).isoformat(),
                fencing_token=max(1, current.fencing_token + 1),
                schema_version="1.1", updated_at=now.isoformat(),
            )
            self._write_unlocked(path, updated)
            return updated

    def renew_claim(
        self, *, task_id: str, step_id: str, plan_revision: int,
        expected_revision: int, claim_id: str, fencing_token: int,
        lease_seconds: int = 60,
    ) -> ModelEscalationHandoff:
        lease_seconds = self._lease_seconds(lease_seconds)
        path = self._path(task_id, step_id, plan_revision)
        with _file_lock(path):
            current = self._read_unlocked(path, task_id, step_id)
            self._owned_claim(
                current, expected_revision=expected_revision,
                claim_id=claim_id, fencing_token=fencing_token,
            )
            now = datetime.fromisoformat(self._now())
            expiry = datetime.fromisoformat(current.claim_expires_at.replace("Z", "+00:00"))
            if expiry <= now:
                raise ModelEscalationHandoffError("Claim lease has expired.")
            updated = replace(
                current, revision=current.revision + 1,
                claim_expires_at=(now + timedelta(seconds=lease_seconds)).isoformat(),
                updated_at=now.isoformat(),
            )
            self._write_unlocked(path, updated)
            return updated

    def reclaim_expired(
        self, *, task_id: str, step_id: str, plan_revision: int,
        expected_revision: int, claim_id: str, lease_seconds: int = 60,
    ) -> ModelEscalationHandoff:
        _nonnegative(expected_revision, "expected_revision")
        _text(claim_id, "claim_id", 128)
        lease_seconds = self._lease_seconds(lease_seconds)
        path = self._path(task_id, step_id, plan_revision)
        with _file_lock(path):
            current = self._read_unlocked(path, task_id, step_id)
            if current.revision != expected_revision:
                raise ModelEscalationHandoffError("Stale handoff revision.")
            if current.status != "claimed":
                raise ModelEscalationHandoffError("Only claimed handoffs can be reclaimed.")
            if current.schema_version != "1.1" or current.claim_expires_at is None:
                raise ModelEscalationHandoffError(
                    "Legacy claimed handoff has no lease; manual intervention required."
                )
            now = datetime.fromisoformat(self._now())
            expiry = datetime.fromisoformat(current.claim_expires_at.replace("Z", "+00:00"))
            if expiry > now:
                raise ModelEscalationHandoffError("Claim lease has not expired.")
            updated = replace(
                current, revision=current.revision + 1,
                claim_id=claim_id,
                claim_expires_at=(now + timedelta(seconds=lease_seconds)).isoformat(),
                fencing_token=current.fencing_token + 1,
                updated_at=now.isoformat(),
            )
            self._write_unlocked(path, updated)
            return updated

    def complete(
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
                current, revision=current.revision + 1,
                status="completed", claim_expires_at=None, updated_at=now,
            )
            self._write_unlocked(path, updated)
            return updated

    def abandon(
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
                current, revision=current.revision + 1,
                status="abandoned", claim_expires_at=None, updated_at=now,
            )
            self._write_unlocked(path, updated)
            return updated
'''

    # Existing tests must explicitly present the fencing token returned by claim().
    test_src = replace_once(
        test_src,
        '''    completed = store.complete(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-a",
    )''',
        '''    completed = store.complete(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-a",
        fencing_token=claimed.fencing_token,
    )''',
        "complete test token"
    )
    test_src = replace_once(
        test_src,
        '''        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-b",
        )''',
        '''        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-b",
            fencing_token=1,
        )''',
        "wrong-owner test token"
    )
    test_src = replace_once(
        test_src,
        '''        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=0, claim_id="worker-a",
        )''',
        '''        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=0, claim_id="worker-a",
            fencing_token=claimed.fencing_token,
        )''',
        "stale-revision test token"
    )
    # Bind the existing claim in the stale-revision test.
    test_src = replace_once(
        test_src,
        '''    store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )

    with pytest.raises(ModelEscalationHandoffError):
        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=0''',
        '''    claimed = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )

    with pytest.raises(ModelEscalationHandoffError):
        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=0''',
        "stale-revision claim binding"
    )
    test_src = replace_once(
        test_src,
        '''    abandoned = store.abandon(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-a",
    )''',
        '''    abandoned = store.abandon(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-a",
        fencing_token=1,
    )''',
        "abandon token"
    )

    # Add deterministic lease, reclaim, stale-owner, and legacy compatibility tests.
    test_src += '''

def test_handoff_lease_renewal_and_expiry_reclaim(tmp_path):
    now = [__import__("datetime").datetime(2026, 1, 1, tzinfo=__import__("datetime").timezone.utc)]
    store = ModelEscalationHandoffStore(tmp_path, clock=lambda: now[0])
    create(store)
    first = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a", lease_seconds=5,
    )
    assert first.fencing_token == 1
    with pytest.raises(ModelEscalationHandoffError):
        store.reclaim_expired(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-b",
        )

    renewed = store.renew_claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-a",
        fencing_token=first.fencing_token, lease_seconds=10,
    )
    assert renewed.fencing_token == first.fencing_token
    assert renewed.revision == 2

    now[0] += __import__("datetime").timedelta(seconds=11)
    reclaimed = store.reclaim_expired(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=2, claim_id="worker-b", lease_seconds=20,
    )
    assert reclaimed.claim_id == "worker-b"
    assert reclaimed.fencing_token == 2
    assert reclaimed.revision == 3

    with pytest.raises(ModelEscalationHandoffError):
        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=3, claim_id="worker-a",
            fencing_token=first.fencing_token,
        )

    completed = store.complete(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=3, claim_id="worker-b",
        fencing_token=reclaimed.fencing_token,
    )
    assert completed.status == "completed"
    assert completed.claim_expires_at is None


def test_legacy_v10_pending_can_be_claimed_but_legacy_claimed_is_not_reclaimed(tmp_path):
    import json

    store = ModelEscalationHandoffStore(tmp_path)
    create(store)
    path = next(tmp_path.glob("task-v33-*.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["schema_version"] = "1.0"
    path.write_text(json.dumps(data), encoding="utf-8")

    claimed = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    assert claimed.schema_version == "1.1"
    assert claimed.fencing_token == 1

    legacy = claimed.to_dict()
    legacy["schema_version"] = "1.0"
    legacy.pop("claim_expires_at")
    legacy.pop("fencing_token")
    path.write_text(json.dumps(legacy), encoding="utf-8")

    with pytest.raises(ModelEscalationHandoffError):
        store.reclaim_expired(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-b",
        )
'''

    # An expired owner must lose completion and abandonment rights
    # immediately, even before another worker reclaims the handoff.
    test_src += '''

def test_expired_claim_owner_cannot_complete_or_abandon_before_reclaim(tmp_path):
    from datetime import datetime, timedelta, timezone

    now = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
    store = ModelEscalationHandoffStore(tmp_path, clock=lambda: now[0])
    create(store)

    claimed = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a", lease_seconds=5,
    )

    now[0] += timedelta(seconds=6)

    with pytest.raises(ModelEscalationHandoffError):
        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-a",
            fencing_token=claimed.fencing_token,
        )

    with pytest.raises(ModelEscalationHandoffError):
        store.abandon(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-a",
            fencing_token=claimed.fencing_token,
        )

    unchanged = store.load(
        task_id="task-v33", step_id="step-alpha", plan_revision=1
    )
    assert unchanged.status == "claimed"
    assert unchanged.revision == 1
    assert unchanged.claim_id == "worker-a"
    ast.parse(src)
    ast.parse(test_src)

    backup.mkdir(parents=True, exist_ok=False)
    shutil.copy2(module, backup / module.name)
    shutil.copy2(tests, backup / tests.name)

    try:
        atomic_write(module, src)
        changed.append(module)
        atomic_write(tests, test_src)
        changed.append(tests)

        for p in changed:
            lines.append(f"UPDATED {p}: {sha(p)}")

        # Targeted tests.
        code, output = run([
            sys.executable, "-m", "pytest",
            "tests/test_model_escalation_handoff.py", "-q"
        ])
        lines.append("\n=== TARGETED TESTS ===\n" + output)
        if code != 0:
            raise RuntimeError(f"Targeted tests failed: exit {code}")

        # Full test suite.
        code, output = run([sys.executable, "-m", "pytest", "-q"])
        lines.append("\n=== FULL TEST SUITE ===\n" + output)
        if code != 0:
            raise RuntimeError(f"Full test suite failed: exit {code}")

        # AST validation.
        ast.parse(module.read_text(encoding="utf-8"))
        ast.parse(tests.read_text(encoding="utf-8"))
        lines.append("\nAST: PASS")

        # Whitespace validation.
        code, output = run(["git", "diff", "--check"])
        lines.append("\n=== GIT DIFF CHECK ===\n" + output)
        if code != 0:
            raise RuntimeError(f"git diff --check failed: exit {code}")

        lines.append("\nROLLBACK: NOT REQUIRED")
        lines.append("\nBACKUP: " + str(backup))
        lines.append("\nFINAL SHA256:")
        for p in changed:
            lines.append(f"{p}: {sha(p)}")

    except Exception:
        lines.append("\n=== FAILURE ===\n" + traceback.format_exc())
        for p in reversed(changed):
            original = backup / p.name
            if original.exists():
                shutil.copy2(original, p)
        rolled_back = True
        lines.append("\nROLLBACK: EXECUTED")
        for p in EXPECTED:
            lines.append(f"RESTORED {p}: {sha(p)}")

finally:
    report.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nREPORT: {report}")
    if rolled_back:
        sys.exit(2)
