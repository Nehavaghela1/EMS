"""Scheduled performance jobs (package 10, A7)."""

import logging

from app.db.rls import bind_tenant_to_session
from app.db.session import SessionLocal
from app.modules.performance.cycle_service import CycleRunService
from app.workers.celery_app import celery_app

logger = logging.getLogger("app")


def get_task_db_session():
    """Session factory for tasks. Overridable by tests."""
    return SessionLocal()


@celery_app.task(name="app.workers.tasks.performance.push_due_hikes_task")
def push_due_hikes_task() -> int:
    """Every minute: write each approved hike whose push date and time has come as a
    salary revision. Idempotent: a hike already written is skipped, so a retried or
    overlapping run writes nothing twice."""
    db = get_task_db_session()
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        pushed = CycleRunService(db).push_due_hikes()
        if pushed:
            logger.info("performance hikes pushed", extra={"count": pushed})
        return pushed
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.performance.publish_due_cycles_task")
def publish_due_cycles_task() -> int:
    """Package 25 (finding 21), hourly: a started cycle set to publish automatically is
    published once its publish period has begun. Idempotent: a published cycle is
    skipped."""
    db = get_task_db_session()
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        published = CycleRunService(db).publish_due_cycles()
        if published:
            logger.info("appraisal cycles published", extra={"count": published})
        return published
    finally:
        db.close()
