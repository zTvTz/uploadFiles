from pathlib import Path
import sys

runner = Path(sys.argv[1])
text = runner.read_text(encoding="utf-8-sig")

def replace_once(old, new, label):
    global text
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one match, got {count}")
    text = text.replace(old, new, 1)

replace_once(
    "236EBFFE3C3AF7D2F85E0F119ACB4F5E0BB20C85B2D4C17C08F6EEC18E758B10",
    "7664C6215F89884CDAFB067574E322B99B5F3B78E950ADF14EC71736908CA537",
    "current source baseline"
)

replace_once(
    '''        if current.fencing_token != fencing_token:
            raise ModelEscalationHandoffError("Stale fencing token.")
''',
    '''        if current.fencing_token != fencing_token:
            raise ModelEscalationHandoffError("Stale fencing token.")
        if current.claim_expires_at is None:
            raise ModelEscalationHandoffError("Claim lease is missing.")
        expiry = datetime.fromisoformat(
            current.claim_expires_at.replace("Z", "+00:00")
        )
        now = datetime.fromisoformat(self._now())
        if expiry <= now:
            raise ModelEscalationHandoffError("Claim lease has expired.")
''',
    "expired lease owner fencing"
)

new_block = """    # An expired owner must lose completion and abandonment rights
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


    # Syntax validation before touching source.
"""

replace_once(
    '    # Syntax validation before touching source.\n',
    new_block,
    "expired owner regression test"
)

runner.write_text(text, encoding="utf-8", newline="\n")
print("REVISED RUNNER:", runner)
print("BASELINE HASH UPDATED: PASS")
print("EXPIRED-OWNER FENCING CHECK ADDED: PASS")
print("REGRESSION TEST ADDED: PASS")