"""Tests for Package 13: Projects Pass 1 (hierarchy, N54, statuses, layouts, dashboard)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.modules.projects.core_service import (
    ProjectsCoreService,
    check_status_transition,
    check_subtask_depth,
    compute_parent_completion_pct,
    filter_n54_external,
    get_box9_settings,
    update_box9_settings,
)
from app.modules.projects.models import Project, Task


def test_compute_parent_completion_pct():
    assert compute_parent_completion_pct([]) == 0
    assert compute_parent_completion_pct([100, 0]) == 50
    assert compute_parent_completion_pct([100, 50, 0]) == 50


def test_check_subtask_depth():
    check_subtask_depth(1, 3)
    check_subtask_depth(3, 3)
    with pytest.raises(ValidationError):
        check_subtask_depth(4, 3)


def test_filter_n54_external():
    class _Item:
        def __init__(self, is_external: bool) -> None:
            self.is_external = is_external

    internal = _Item(False)
    external = _Item(True)
    items = [internal, external]
    assert filter_n54_external(items, include_external=True) == [internal, external]
    assert filter_n54_external(items, include_external=False) == [internal]
    assert filter_n54_external(items, external_only=True) == [external]


def test_check_status_transition():
    allowed = {"todo": ["in_progress"], "in_progress": ["done"]}
    check_status_transition("todo", "in_progress", mode="restricted", allowed_transitions=allowed)
    check_status_transition("todo", "done", mode="free", allowed_transitions=allowed)
    with pytest.raises(ValidationError):
        check_status_transition("todo", "done", mode="restricted", allowed_transitions=allowed)


def test_box9_settings_roundtrip():
    cid = uuid.uuid4()
    s = get_box9_settings(cid)
    assert s["subtask_depth_limit"] == 3
    updated = update_box9_settings(
        cid, {"subtask_depth_limit": 5, "status_transitions": "restricted"}
    )
    assert updated["subtask_depth_limit"] == 5
    assert updated["status_transitions"] == "restricted"


def test_projects_core_hierarchy_n54_and_isolation(db, company_a, company_b):
    from app.db.rls import bind_tenant_to_session

    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    svc = ProjectsCoreService(db)
    proj = Project(
        company_id=company_a.company_id,
        name="Core Proj",
        code=f"CP-{uuid.uuid4().hex[:6]}",
        is_external=False,
    )
    db.add(proj)
    db.commit()
    db.refresh(proj)

    # TaskList N54
    tl_int = svc.create_task_list(
        company_a.company_id, proj.id, name="Internal List", is_external=False
    )
    tl_ext = svc.create_task_list(
        company_a.company_id, proj.id, name="External List", is_external=True
    )
    assert len(svc.list_task_lists(company_a.company_id, proj.id, include_external=True)) == 2
    assert [
        t.id for t in svc.list_task_lists(company_a.company_id, proj.id, include_external=False)
    ] == [tl_int.id]
    assert [
        t.id for t in svc.list_task_lists(company_a.company_id, proj.id, external_only=True)
    ] == [tl_ext.id]

    # Tenant isolation: company_b gets 404
    with pytest.raises(NotFoundError):
        svc.list_task_lists(company_b.company_id, proj.id)
    with pytest.raises(NotFoundError):
        svc.get_project_dashboard(company_b.company_id, proj.id)

    # Subtask depth & completion_pct rollup
    parent = svc.create_subtask(
        company_a.company_id, proj.id, None, title="Parent", task_list_id=tl_int.id
    )
    c1 = svc.create_subtask(
        company_a.company_id,
        proj.id,
        parent.id,
        title="Child 1",
        completion_pct=100,
        due_date=date(2026, 12, 31),
    )
    svc.create_subtask(company_a.company_id, proj.id, parent.id, title="Child 2", completion_pct=0)
    db.refresh(parent)
    assert parent.completion_pct == 50

    # Depth limit 3 -> 4th level fails
    update_box9_settings(company_a.company_id, {"subtask_depth_limit": 2})
    with pytest.raises(ValidationError):
        svc.create_subtask(company_a.company_id, proj.id, c1.id, title="Too Deep")

    # Custom status in use cannot be deleted
    st = svc.create_status(company_a.company_id, name="qa_review")
    t_used = Task(
        company_id=company_a.company_id,
        project_id=proj.id,
        title="Used",
        status="qa_review",
        status_id=st.id,
    )
    db.add(t_used)
    db.commit()
    with pytest.raises(ConflictError):
        svc.delete_status(company_a.company_id, st.id)
