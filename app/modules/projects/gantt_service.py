import uuid
from collections import defaultdict, deque

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.modules.projects.gantt_schemas import (
    BaselineCreateRequest,
    BaselineResponse,
    DependencyCreateRequest,
    DependencyResponse,
    GanttChartResponse,
    GanttTaskBar,
    WorkflowRuleCreateRequest,
    WorkflowRuleResponse,
)
from app.modules.projects.models import (
    Project,
    ProjectBaseline,
    ProjectWorkflowRule,
    Task,
    TaskDependency,
)


def detect_dependency_cycle(
    edges: list[tuple[uuid.UUID, uuid.UUID]],
    new_predecessor: uuid.UUID,
    new_successor: uuid.UUID,
) -> list[uuid.UUID] | None:
    """Return the cycle path if adding (new_predecessor -> new_successor) creates a cycle."""
    if new_predecessor == new_successor:
        return [new_predecessor, new_successor]

    adj: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for pred, succ in edges:
        adj[pred].append(succ)

    # Check if new_predecessor is reachable from new_successor
    visited: set[uuid.UUID] = set()
    parent: dict[uuid.UUID, uuid.UUID | None] = {new_successor: None}
    queue: deque[uuid.UUID] = deque([new_successor])

    while queue:
        curr = queue.popleft()
        if curr == new_predecessor:
            path = [new_predecessor]
            node = parent[curr]
            while node is not None:
                path.append(node)
                node = parent[node]
            path.reverse()
            return path
        for nxt in adj.get(curr, []):
            if nxt not in visited:
                visited.add(nxt)
                parent[nxt] = curr
                queue.append(nxt)
    return None


def compute_critical_path_and_slack(
    durations: dict[uuid.UUID, int],
    edges: list[tuple[uuid.UUID, uuid.UUID, int]],
) -> tuple[dict[uuid.UUID, int], list[uuid.UUID]]:
    """Compute slack_days per task and the critical path (tasks with 0 slack)."""
    if not durations:
        return {}, []

    adj: dict[uuid.UUID, list[tuple[uuid.UUID, int]]] = defaultdict(list)
    rev_adj: dict[uuid.UUID, list[tuple[uuid.UUID, int]]] = defaultdict(list)
    in_degree: dict[uuid.UUID, int] = {tid: 0 for tid in durations}

    for pred, succ, lag in edges:
        if pred in durations and succ in durations:
            adj[pred].append((succ, lag))
            rev_adj[succ].append((pred, lag))
            in_degree[succ] += 1

    queue: deque[uuid.UUID] = deque([tid for tid, deg in in_degree.items() if deg == 0])
    topo: list[uuid.UUID] = []
    while queue:
        u = queue.popleft()
        topo.append(u)
        for v, _ in adj[u]:
            in_degree[v] -= 1
            if in_degree[v] == 0:
                queue.append(v)

    es: dict[uuid.UUID, int] = {tid: 0 for tid in durations}
    ef: dict[uuid.UUID, int] = {}
    for u in topo:
        ef[u] = es[u] + durations[u]
        for v, lag in adj[u]:
            es[v] = max(es[v], ef[u] + lag)

    project_end = max(ef.values(), default=0)
    lf: dict[uuid.UUID, int] = {tid: project_end for tid in durations}
    ls: dict[uuid.UUID, int] = {}
    for u in reversed(topo):
        for v, lag in adj[u]:
            lf[u] = min(lf[u], ls[v] - lag)
        ls[u] = lf[u] - durations[u]

    slack: dict[uuid.UUID, int] = {tid: max(0, ls[tid] - es[tid]) for tid in durations}
    critical = [tid for tid in topo if slack[tid] == 0]
    return slack, critical


class GanttService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _ensure_project(self, company_id: uuid.UUID, project_id: uuid.UUID) -> Project:
        res = await self.db.execute(
            select(Project).where(and_(Project.id == project_id, Project.company_id == company_id))
        )
        proj = res.scalar_one_or_none()
        if not proj:
            raise NotFoundError("Project not found")
        return proj

    async def create_dependency(
        self, company_id: uuid.UUID, project_id: uuid.UUID, data: DependencyCreateRequest
    ) -> DependencyResponse:
        await self._ensure_project(company_id, project_id)
        existing_res = await self.db.execute(
            select(TaskDependency).where(
                and_(
                    TaskDependency.company_id == company_id,
                    TaskDependency.project_id == project_id,
                    TaskDependency.deleted_at.is_(None),
                )
            )
        )
        edges = [(d.predecessor_id, d.successor_id) for d in existing_res.scalars().all()]
        cycle = detect_dependency_cycle(edges, data.predecessor_id, data.successor_id)
        if cycle:
            cycle_str = " -> ".join(str(c) for c in cycle)
            raise ValidationError(f"Dependency would create a cycle: {cycle_str}")

        dep = TaskDependency(
            company_id=company_id,
            project_id=project_id,
            predecessor_id=data.predecessor_id,
            successor_id=data.successor_id,
            dependency_type=data.dependency_type,
            lag_days=data.lag_days,
        )
        self.db.add(dep)
        await self.db.commit()
        await self.db.refresh(dep)
        return DependencyResponse.model_validate(dep)

    async def get_gantt_chart(
        self, company_id: uuid.UUID, project_id: uuid.UUID
    ) -> GanttChartResponse:
        await self._ensure_project(company_id, project_id)
        tasks_res = await self.db.execute(
            select(Task).where(and_(Task.company_id == company_id, Task.project_id == project_id))
        )
        tasks = tasks_res.scalars().all()

        deps_res = await self.db.execute(
            select(TaskDependency).where(
                and_(
                    TaskDependency.company_id == company_id,
                    TaskDependency.project_id == project_id,
                    TaskDependency.deleted_at.is_(None),
                )
            )
        )
        deps = deps_res.scalars().all()

        durations: dict[uuid.UUID, int] = {}
        for t in tasks:
            if t.start_date and t.due_date:
                durations[t.id] = max(1, (t.due_date - t.start_date).days + 1)
            else:
                durations[t.id] = 1

        edges = [(d.predecessor_id, d.successor_id, d.lag_days) for d in deps]
        slack_map, critical_ids = compute_critical_path_and_slack(durations, edges)
        critical_set = set(critical_ids)

        bars = [
            GanttTaskBar(
                id=t.id,
                title=t.title,
                start_date=t.start_date,
                due_date=t.due_date,
                duration_days=durations[t.id],
                slack_days=slack_map.get(t.id, 0),
                is_critical=t.id in critical_set,
            )
            for t in tasks
        ]
        return GanttChartResponse(
            project_id=project_id,
            tasks=bars,
            dependencies=[DependencyResponse.model_validate(d) for d in deps],
            critical_path_ids=critical_ids,
        )

    async def create_baseline(
        self,
        company_id: uuid.UUID,
        project_id: uuid.UUID,
        user_id: uuid.UUID,
        data: BaselineCreateRequest,
    ) -> BaselineResponse:
        await self._ensure_project(company_id, project_id)
        tasks_res = await self.db.execute(
            select(Task).where(and_(Task.company_id == company_id, Task.project_id == project_id))
        )
        snapshot = [
            {
                "task_id": str(t.id),
                "title": t.title,
                "start_date": t.start_date.isoformat() if t.start_date else None,
                "due_date": t.due_date.isoformat() if t.due_date else None,
            }
            for t in tasks_res.scalars().all()
        ]
        baseline = ProjectBaseline(
            company_id=company_id,
            project_id=project_id,
            name=data.name,
            snapshot_json=snapshot,
            created_by=user_id,
        )
        self.db.add(baseline)
        await self.db.commit()
        await self.db.refresh(baseline)
        return BaselineResponse.model_validate(baseline)

    async def list_baselines(
        self, company_id: uuid.UUID, project_id: uuid.UUID
    ) -> list[BaselineResponse]:
        await self._ensure_project(company_id, project_id)
        res = await self.db.execute(
            select(ProjectBaseline).where(
                and_(
                    ProjectBaseline.company_id == company_id,
                    ProjectBaseline.project_id == project_id,
                    ProjectBaseline.deleted_at.is_(None),
                )
            )
        )
        return [BaselineResponse.model_validate(b) for b in res.scalars().all()]

    async def create_workflow_rule(
        self, company_id: uuid.UUID, data: WorkflowRuleCreateRequest
    ) -> WorkflowRuleResponse:
        if data.project_id:
            await self._ensure_project(company_id, data.project_id)
        rule = ProjectWorkflowRule(
            company_id=company_id,
            project_id=data.project_id,
            name=data.name,
            trigger_event=data.trigger_event,
            conditions_json=data.conditions_json,
            actions_json=data.actions_json,
            is_active=True,
        )
        self.db.add(rule)
        await self.db.commit()
        await self.db.refresh(rule)
        return WorkflowRuleResponse.model_validate(rule)

    async def list_workflow_rules(self, company_id: uuid.UUID) -> list[WorkflowRuleResponse]:
        res = await self.db.execute(
            select(ProjectWorkflowRule).where(
                and_(
                    ProjectWorkflowRule.company_id == company_id,
                    ProjectWorkflowRule.deleted_at.is_(None),
                )
            )
        )
        return [WorkflowRuleResponse.model_validate(r) for r in res.scalars().all()]
