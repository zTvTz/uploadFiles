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


def create(store, plan_revision=1):
    return store.create(
        task_id="task-v33",
        step_id="step-alpha",
        plan_revision=plan_revision,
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
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    assert claimed.status == "claimed"
    assert claimed.revision == 1

    completed = store.complete(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-a",
    )
    assert completed.status == "completed"
    assert completed.revision == 2


def test_handoff_rejects_wrong_claim_owner(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)
    store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )

    with pytest.raises(ModelEscalationHandoffError):
        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=1, claim_id="worker-b",
        )


def test_handoff_rejects_stale_revision(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)
    store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )

    with pytest.raises(ModelEscalationHandoffError):
        store.complete(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=0, claim_id="worker-a",
        )


def test_handoff_concurrent_claim_has_single_winner(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)
    create(store)

    def attempt(claim_id):
        try:
            return store.claim(
                task_id="task-v33", step_id="step-alpha", plan_revision=1,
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
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    abandoned = store.abandon(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=1, claim_id="worker-a",
    )
    assert abandoned.status == "abandoned"

    with pytest.raises(ModelEscalationHandoffError):
        store.claim(
            task_id="task-v33", step_id="step-alpha", plan_revision=1,
            expected_revision=2, claim_id="worker-b",
        )

def test_handoffs_are_isolated_by_plan_revision(tmp_path):
    store = ModelEscalationHandoffStore(tmp_path)

    first = create(store, plan_revision=1)
    second = create(store, plan_revision=2)

    assert first.plan_revision == 1
    assert second.plan_revision == 2
    assert first.handoff_id != second.handoff_id

    loaded_first = store.load(
        task_id="task-v33", step_id="step-alpha", plan_revision=1
    )
    loaded_second = store.load(
        task_id="task-v33", step_id="step-alpha", plan_revision=2
    )

    assert loaded_first == first
    assert loaded_second == second

    claimed_first = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=1,
        expected_revision=0, claim_id="worker-a",
    )
    claimed_second = store.claim(
        task_id="task-v33", step_id="step-alpha", plan_revision=2,
        expected_revision=0, claim_id="worker-b",
    )

    assert claimed_first.status == "claimed"
    assert claimed_second.status == "claimed"
    assert claimed_first.claim_id != claimed_second.claim_id

