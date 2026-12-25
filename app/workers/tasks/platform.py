"""Spec 13.1: `export_audit_logs_csv` — queued by `POST /audit-logs/export`
(route 129), same "unbounded row count" reason as attendance export.
Includes cleanup_expired_exports_task for removing exports older than 24h.
"""

import csv
import json
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from datetime import date as date_cls

from sqlalchemy import delete, select

from app.core.config import settings
from app.core.csv_safety import csv_safe_cell
from app.core.exceptions import ExportTooLargeError
from app.db.rls import bind_tenant_to_session
from app.db.session import SessionLocal
from app.modules.platform.rate_fetcher import OfficialPageFetcher, PageFetcher
from app.modules.platform.repository import AuditRepository
from app.modules.platform.service import RateCheckService
from app.workers.celery_app import celery_app
from app.workers.tasks.email import send_email_task

logger = logging.getLogger("app")


def get_task_db_session():
    """Session factory for tasks. Overridable by tests."""
    return SessionLocal()


@celery_app.task(name="app.workers.tasks.platform.export_audit_logs_csv_task")
def export_audit_logs_csv_task(
    *,
    company_id: str,
    requester_id: str | None = None,
    action: str | None = None,
    actor_email: str | None = None,
    entity_type: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict:
    """13.2 rule 1: takes ids/strings, not objects. Rule 2: opens its own
    session and binds the tenant context. Rule 3: idempotent — re-running
    just regenerates the same export. Row cap enforced at 100,000.
    """
    db = get_task_db_session()
    try:
        cid = uuid.UUID(company_id)
        bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)

        parsed_from = date_cls.fromisoformat(date_from) if date_from else None
        parsed_to = date_cls.fromisoformat(date_to) if date_to else None

        repo = AuditRepository(db)
        count = repo.count_for_export(
            company_id=cid,
            action=action,
            actor_email=actor_email,
            entity_type=entity_type,
            date_from=parsed_from,
            date_to=parsed_to,
        )
        if count > 100_000:
            raise ExportTooLargeError(
                "Audit log export exceeds maximum limit of 100,000 rows. "
                "Please narrow your search filters."
            )

        rows = repo.list_for_export(
            company_id=cid,
            action=action,
            actor_email=actor_email,
            entity_type=entity_type,
            date_from=parsed_from,
            date_to=parsed_to,
        )
        if len(rows) > 100_000:
            raise ExportTooLargeError(
                "Audit log export exceeds maximum limit of 100,000 rows. "
                "Please narrow your search filters."
            )

        os.makedirs(settings.EXPORT_DIR, exist_ok=True)
        file_name = f"audit_logs_{cid}_{uuid.uuid4().hex[:8]}.csv"
        file_path = os.path.join(settings.EXPORT_DIR, file_name)
        with open(file_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "created_at",
                    "actor_email",
                    "action",
                    "entity_type",
                    "entity_id",
                    "ip_address",
                    "request_id",
                    "details",
                ]
            )
            for row in rows:
                details_json = json.dumps(row.details) if row.details is not None else ""
                writer.writerow(
                    [
                        csv_safe_cell(row.created_at.isoformat()),
                        csv_safe_cell(row.actor_email or ""),
                        csv_safe_cell(row.action),
                        csv_safe_cell(row.entity_type or ""),
                        csv_safe_cell(str(row.entity_id) if row.entity_id else ""),
                        csv_safe_cell(str(row.ip_address) if row.ip_address else ""),
                        csv_safe_cell(str(row.request_id) if row.request_id else ""),
                        csv_safe_cell(details_json),
                    ]
                )

        now = datetime.now(UTC)
        expires_at = now + timedelta(hours=24)

        logger.info(
            "audit_logs_csv_exported",
            extra={"company_id": company_id, "file_path": file_path, "row_count": len(rows)},
        )
        return {
            "company_id": company_id,
            "requester_id": requester_id,
            "file_path": file_path,
            "row_count": len(rows),
            "expires_at": expires_at.isoformat(),
        }
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.platform.cleanup_expired_exports_task")
def cleanup_expired_exports_task() -> int:
    """Removes files in settings.EXPORT_DIR older than 24 hours (by modified time)
    whose names start with a known export prefix (audit_logs_, employees_, attendance_);
    logs counts only.
    """
    export_dir = getattr(settings, "EXPORT_DIR", "var/exports")
    if not os.path.exists(export_dir):
        return 0

    cutoff = datetime.now(UTC) - timedelta(hours=24)
    cutoff_ts = cutoff.timestamp()
    deleted_count = 0
    known_prefixes = ("audit_logs_", "employees_", "attendance_")

    for fname in os.listdir(export_dir):
        if not fname.startswith(known_prefixes):
            continue
        fpath = os.path.join(export_dir, fname)
        try:
            stat = os.stat(fpath)
            if stat.st_mtime < cutoff_ts:
                os.remove(fpath)
                deleted_count += 1
        except OSError as e:
            logger.warning(
                "failed_to_delete_expired_export",
                extra={"file_path": fpath, "error": str(e)},
            )

    logger.info("expired_exports_cleaned", extra={"deleted_count": deleted_count})
    return deleted_count


@celery_app.task(name="app.workers.tasks.platform.cleanup_old_notifications_task")
def cleanup_old_notifications_task() -> int:
    """T7 / D7: Daily scheduled job to delete read notifications older than each
    company's ``notifications.read_retention_days`` (package 23; 90 by default), in
    batches of 1000, company by company; logs counts only. Unread ones are kept."""
    from app.modules.identity.models import Company
    from app.modules.identity.service import SettingsService
    from app.modules.platform.models import Notification

    db = get_task_db_session()
    deleted_total = 0
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        company_ids = list(db.scalars(select(Company.id)).all())
        for cid in company_ids:
            bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
            days = int(SettingsService(db).value(cid, "notifications.read_retention_days"))
            cutoff = datetime.now(UTC) - timedelta(days=days)
            while True:
                ids = list(
                    db.scalars(
                        select(Notification.id)
                        .where(
                            Notification.company_id == cid,
                            Notification.is_read.is_(True),
                            Notification.read_at.is_not(None),
                            Notification.read_at < cutoff,
                        )
                        .limit(1000)
                    ).all()
                )
                if not ids:
                    break
                db.execute(delete(Notification).where(Notification.id.in_(ids)))
                db.commit()
                deleted_total += len(ids)

        logger.info("old_notifications_cleaned", extra={"deleted_count": deleted_total})
        return deleted_total
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.platform.sweep_chat_retention_task")
def sweep_chat_retention_task() -> dict[str, int]:
    """Package 7: daily at 03:15 UTC. For each company, permanently deletes chat messages
    older than its ``chat.retention_days`` with their attachments and mentions, and logs
    the counts removed per company (never a message body)."""
    from app.modules.chat.service import ChatService
    from app.modules.identity.models import Company

    db = get_task_db_session()
    totals = {"companies": 0, "messages": 0, "attachments": 0, "mentions": 0, "files": 0}
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        company_ids = list(db.scalars(select(Company.id)).all())
        for cid in company_ids:
            bind_tenant_to_session(db, company_id=cid, is_platform_admin=False)
            removed = ChatService(db).sweep_retention(cid)
            totals["companies"] += 1
            for key in ("messages", "attachments", "mentions", "files"):
                totals[key] += int(removed[key])
            if removed["messages"]:
                logger.info(
                    "chat_retention_swept",
                    extra={"company_id": str(cid), **removed},
                )
        logger.info("chat_retention_sweep_done", extra=totals)
        return totals
    finally:
        db.close()


def get_page_fetcher() -> PageFetcher:
    """The fetcher the rate check uses. Overridable by tests, which never call a real site."""
    return OfficialPageFetcher()


@celery_app.task(name="app.workers.tasks.platform.check_rate_sources_task")
def check_rate_sources_task() -> dict:
    """5.9: daily. Reads every active rate source that is due, one at a time, and records
    whether its page changed. It never changes a live rate: a changed page only makes a draft
    and notifies the super admins. Also sends the stale-rate reminders."""
    db = get_task_db_session()
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        result = RateCheckService(db).run(get_page_fetcher())
        logger.info("rate_sources_checked", extra=result)
        return result
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.platform.run_approval_turnaround_task")
def run_approval_turnaround_task() -> dict[str, int]:
    """Daily (phase 4): remind approvers of requests waiting past their flow's turnaround,
    and move requests on past the escalation limit. Runs over every company."""
    from app.modules.platform.service import ApprovalEngine

    db = get_task_db_session()
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        result = ApprovalEngine(db).run_turnaround()
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.platform.sweep_calendar_reminders_task")
def sweep_calendar_reminders_task() -> dict[str, int]:
    """Every minute (package UI-03): fire calendar reminders whose time has come. Each
    is marked ``reminded_at`` in the same commit as its notification, so it fires once.
    Runs over every company."""
    from app.modules.platform.service import CalendarService

    db = get_task_db_session()
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        service = CalendarService(db)
        fired = service.sweep_due()
        db.commit()
        # 9A H6: emails only after the commit, so a rolled-back sweep sends nothing.
        for message in service.outbox:
            send_email_task.delay(**message)
        return {"fired": fired}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.platform.deliver_support_ticket_task")
def deliver_support_ticket_task(ticket_id: str) -> dict:
    """Package 19 (A3): send one saved support ticket. The ticket is committed before
    this is queued, so a failure here only marks it failed for the retry sweep."""
    from app.modules.platform.support_service import SupportDeliveryService

    db = get_task_db_session()
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        status = SupportDeliveryService(db).deliver(uuid.UUID(ticket_id))
        return {"status": status}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.platform.retry_support_deliveries_task")
def retry_support_deliveries_task() -> dict:
    """Package 19 (A3): every ten minutes, retry tickets still pending or failed."""
    from app.modules.platform.support_service import SupportDeliveryService

    db = get_task_db_session()
    try:
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        return {"tried": SupportDeliveryService(db).retry_due()}
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
