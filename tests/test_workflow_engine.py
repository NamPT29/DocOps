import pytest

from server.services import workflow_engine as engine

# Bộ bước thật (T8 bỏ bộ bước thử tests/stage_catalog_fixture.py).
ALL = ["data_entry", "entry_qc", "normalization", "handover"]


def test_availability_follows_enabled_order_and_skips_disabled_stages():
    assert engine.is_available("data_entry", {}, ALL)
    assert not engine.is_available("normalization", {"entry_qc": engine.IN_PROGRESS}, ALL)
    assert engine.is_available("normalization", {"entry_qc": engine.DONE}, ALL)
    # Check nhập tắt: Chuẩn hóa đứng sau Nhập liệu.
    enabled = ["data_entry", "normalization", "handover"]
    assert engine.previous_enabled("normalization", enabled) == "data_entry"
    assert engine.previous_enabled("data_entry", enabled) is None
    assert engine.next_enabled("normalization", enabled) == "handover"
    assert not engine.is_available("handover", {}, ["normalization"])  # bước chưa bật


def test_only_three_manual_actions_remain():
    assert engine.ACTIONS == (engine.START, engine.COMPLETE, engine.REOPEN)
    assert not hasattr(engine, "REJECT")
    with pytest.raises(engine.WorkflowError) as unknown:
        engine.apply_action("normalization", "reject", {"normalization": engine.IN_PROGRESS}, ALL,
                            reason="x")
    assert unknown.value.code == "unknown_action"


def test_start_requires_previous_stage_done():
    with pytest.raises(engine.WorkflowError) as blocked:
        engine.apply_action("handover", engine.START, {}, ALL)
    assert blocked.value.code == "stage_blocked"
    assert engine.apply_action(
        "handover", engine.START, {"normalization": engine.DONE}, ALL
    ) == {"handover": engine.IN_PROGRESS}
    # A stage that was set back to "rejected" in old data can still be started again.
    assert engine.apply_action(
        "normalization", engine.START,
        {"entry_qc": engine.DONE, "normalization": engine.REJECTED}, ALL,
    ) == {"normalization": engine.IN_PROGRESS}


def test_complete_only_from_in_progress():
    with pytest.raises(engine.WorkflowError):
        engine.apply_action("normalization", engine.COMPLETE, {}, ALL)
    assert engine.apply_action(
        "normalization", engine.COMPLETE, {"normalization": engine.IN_PROGRESS}, ALL
    ) == {"normalization": engine.DONE}


def test_reopen_needs_reason_and_no_downstream_progress():
    done = {"normalization": engine.DONE}
    with pytest.raises(engine.WorkflowError) as no_reason:
        engine.apply_action("normalization", engine.REOPEN, done, ALL)
    assert no_reason.value.code == "reason_required"
    with pytest.raises(engine.WorkflowError) as downstream:
        engine.apply_action(
            "normalization", engine.REOPEN, {**done, "handover": engine.IN_PROGRESS}, ALL, reason="x"
        )
    assert downstream.value.code == "downstream_started"
    assert engine.apply_action("normalization", engine.REOPEN, done, ALL, reason="x") == {
        "normalization": engine.IN_PROGRESS
    }


def test_derived_and_disabled_stages_reject_manual_transitions():
    with pytest.raises(engine.WorkflowError) as derived:
        engine.apply_action("data_entry", engine.START, {}, ALL)
    assert derived.value.code == "stage_derived"
    with pytest.raises(engine.WorkflowError) as derived_qc:
        engine.apply_action("entry_qc", engine.START, {"data_entry": engine.DONE}, ALL)
    assert derived_qc.value.code == "stage_derived"
    with pytest.raises(engine.WorkflowError) as disabled:
        engine.apply_action("normalization", engine.START, {}, ["handover"])
    assert disabled.value.code == "stage_disabled"
    with pytest.raises(engine.WorkflowError) as unknown:
        engine.apply_action("nope", engine.START, {}, ALL)
    assert unknown.value.code == "unknown_stage"


def test_derive_entry_statuses():
    derive = engine.derive_entry_statuses
    assert derive(0, 0, 0, 0, 0) == {"data_entry": "pending", "entry_qc": "pending"}
    assert derive(3, 1, 1, 0, 0) == {"data_entry": "in_progress", "entry_qc": "pending"}
    assert derive(2, 2, 2, 0, 0) == {"data_entry": "done", "entry_qc": "pending"}
    assert derive(2, 2, 2, 1, 0) == {"data_entry": "done", "entry_qc": "in_progress"}
    assert derive(2, 2, 2, 0, 2) == {"data_entry": "done", "entry_qc": "done"}
    # entry_qc cannot progress while entry is still incomplete
    assert derive(3, 2, 2, 0, 2)["entry_qc"] == "pending"
