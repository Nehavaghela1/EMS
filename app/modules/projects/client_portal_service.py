import uuid

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.modules.projects.client_portal_schemas import (
    ClientMilestoneOut,
    ClientProjectAccessRequest,
    ClientProjectOut,
    ClientTaskOut,
    ClientUserCreateRequest,
    ClientUserResponse,
)
from app.modules.projects.models import (
    ClientProjectAccess,
    ClientUser,
    Milestone,
    Project,
    Task,
)


class ClientPortalService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _get_active_client(
        self, company_id: uuid.UUID, user_id: uuid.UUID
    ) -> ClientUser:
        res = await self.db.execute(
            select(ClientUser).where(
                and_(
                    ClientUser.company_id == company_id,
                    ClientUser.user_id == user_id,
                    ClientUser.is_active.is_(True),
                    ClientUser.portal_enabled.is_(True),
                    ClientUser.deleted_at.is_(None),
                )
            )
        )
        client = res.scalar_one_or_none()
        if not client:
            raise NotFoundError("Client portal account not found or inactive")
        return client

    async def create_client_user(
        self, company_id: uuid.UUID, data: ClientUserCreateRequest
    ) -> ClientUserResponse:
        client = ClientUser(
            company_id=company_id,
            user_id=data.user_id,
            email=data.email,
            full_name=data.full_name,
            client_org_name=data.client_org_name,
            is_active=True,
            portal_enabled=True,
        )
        self.db.add(client)
        await self.db.commit()
        await self.db.refresh(client)
        return ClientUserResponse.model_validate(client)

    async def deactivate_client_user(
        self, company_id: uuid.UUID, client_user_id: uuid.UUID
    ) -> ClientUserResponse:
        res = await self.db.execute(
            select(ClientUser).where(
                and_(
                    ClientUser.id == client_user_id,
                    ClientUser.company_id == company_id,
                    ClientUser.deleted_at.is_(None),
                )
            )
        )
        client = res.scalar_one_or_none()
        if not client:
            raise NotFoundError("Client user not found")
        client.is_active = False
        client.portal_enabled = False
        await self.db.commit()
        await self.db.refresh(client)
        return ClientUserResponse.model_validate(client)

    async def grant_project_access(
        self,
        company_id: uuid.UUID,
        client_user_id: uuid.UUID,
        data: ClientProjectAccessRequest,
    ) -> dict:
        proj_res = await self.db.execute(
            select(Project).where(
                and_(Project.id == data.project_id, Project.company_id == company_id)
            )
        )
        if not proj_res.scalar_one_or_none():
            raise NotFoundError("Project not found")

        existing_res = await self.db.execute(
            select(ClientProjectAccess).where(
                and_(
                    ClientProjectAccess.company_id == company_id,
                    ClientProjectAccess.client_user_id == client_user_id,
                    ClientProjectAccess.project_id == data.project_id,
                )
            )
        )
        access = existing_res.scalar_one_or_none()
        if access:
            access.modules_json = data.modules_json
        else:
            access = ClientProjectAccess(
                company_id=company_id,
                client_user_id=client_user_id,
                project_id=data.project_id,
                modules_json=data.modules_json,
            )
            self.db.add(access)
        await self.db.commit()
        return {"project_id": str(data.project_id), "modules": data.modules_json}

    async def list_client_projects(
        self, company_id: uuid.UUID, user_id: uuid.UUID
    ) -> list[ClientProjectOut]:
        client = await self._get_active_client(company_id, user_id)
        res = await self.db.execute(
            select(Project, ClientProjectAccess)
            .join(
                ClientProjectAccess,
                and_(
                    ClientProjectAccess.project_id == Project.id,
                    ClientProjectAccess.client_user_id == client.id,
                    ClientProjectAccess.company_id == company_id,
                    ClientProjectAccess.deleted_at.is_(None),
                ),
            )
            .where(Project.company_id == company_id)
        )
        return [
            ClientProjectOut(
                id=proj.id,
                name=proj.name,
                description=proj.description,
                status=proj.status,
                start_date=proj.start_date,
                end_date=proj.end_date,
                modules=access.modules_json,
            )
            for proj, access in res.all()
        ]

    async def list_client_tasks(
        self, company_id: uuid.UUID, user_id: uuid.UUID, project_id: uuid.UUID
    ) -> list[ClientTaskOut]:
        client = await self._get_active_client(company_id, user_id)
        # DB-level check: client must have project access AND tasks module enabled
        access_res = await self.db.execute(
            select(ClientProjectAccess).where(
                and_(
                    ClientProjectAccess.company_id == company_id,
                    ClientProjectAccess.client_user_id == client.id,
                    ClientProjectAccess.project_id == project_id,
                    ClientProjectAccess.deleted_at.is_(None),
                )
            )
        )
        access = access_res.scalar_one_or_none()
        if not access or not access.modules_json.get("tasks", False):
            raise NotFoundError("Project not found")

        # DB-level filter: only external tasks
        tasks_res = await self.db.execute(
            select(Task).where(
                and_(
                    Task.company_id == company_id,
                    Task.project_id == project_id,
                    Task.is_external.is_(True),
                )
            )
        )
        return [
            ClientTaskOut(
                id=t.id,
                project_id=t.project_id,
                title=t.title,
                description=t.description,
                status=t.status,
                priority=t.priority,
                due_date=t.due_date,
                created_at=t.created_at,
            )
            for t in tasks_res.scalars().all()
        ]

    async def list_client_milestones(
        self, company_id: uuid.UUID, user_id: uuid.UUID, project_id: uuid.UUID
    ) -> list[ClientMilestoneOut]:
        client = await self._get_active_client(company_id, user_id)
        access_res = await self.db.execute(
            select(ClientProjectAccess).where(
                and_(
                    ClientProjectAccess.company_id == company_id,
                    ClientProjectAccess.client_user_id == client.id,
                    ClientProjectAccess.project_id == project_id,
                    ClientProjectAccess.deleted_at.is_(None),
                )
            )
        )
        access = access_res.scalar_one_or_none()
        if not access or not access.modules_json.get("milestones", False):
            raise NotFoundError("Project not found")

        ms_res = await self.db.execute(
            select(Milestone).where(
                and_(
                    Milestone.company_id == company_id,
                    Milestone.project_id == project_id,
                )
            )
        )
        return [
            ClientMilestoneOut(
                id=m.id,
                project_id=m.project_id,
                title=m.title,
                description=m.description,
                due_date=m.due_date,
                status=m.status,
                completion_percentage=str(m.completion_percentage),
            )
            for m in ms_res.scalars().all()
        ]
