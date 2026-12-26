"""Spec 13: the Celery app, shared by the worker and beat processes.

    celery -A app.workers.celery_app worker -l info
    celery -A app.workers.celery_app beat   -l info   # exactly ONE instance, ever (13.1)

`CELERY_TASK_ALWAYS_EAGER=true` runs tasks inline for local development
(13.3) — turned off before testing anything about background behaviour
itself, since eager mode hides exactly the bugs async execution introduces.
"""

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "ems_pro",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.workers.tasks.example",
        "app.workers.tasks.attendance",
        "app.workers.tasks.email",
        "app.workers.tasks.identity",
        "app.workers.tasks.platform",
        "app.workers.tasks.hr",
        "app.workers.tasks.projects",
        "app.workers.tasks.performance",
    ],
)

celery_app.conf.update(
    task_always_eager=settings.CELERY_TASK_ALWAYS_EAGER,
    task_store_eager_result=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    # Route 136's `queued`/`started` distinction needs the worker to report
    # STARTED explicitly — Celery only does this when told to.
    task_track_started=True,
)

# The two scheduled jobs 13.1 names. Both run daily and check their own
# condition per-row/per-company rather than firing once a year, since
# companies can each have their own leave-year rollover date (7.2's
# leave_year_start_month) — a single once-a-year crontab entry would only
# ever be correct for one such date.
celery_app.conf.beat_schedule = {
    "expire-activation-tokens-daily": {
        "task": "app.workers.tasks.identity.expire_activation_tokens",
        "schedule": crontab(hour=2, minute=0),
    },
    "delete-expired-exports-hourly": {
        "task": "app.workers.tasks.hr.delete_expired_exports_task",
        "schedule": crontab(minute=0),
    },
    "apply-due-exits-hourly": {
        "task": "app.workers.tasks.hr.apply_due_exits_task",
        "schedule": crontab(minute=15),
    },
    "cleanup-expired-exports-daily": {
        "task": "app.workers.tasks.platform.cleanup_expired_exports_task",
        "schedule": crontab(hour=3, minute=30),
    },
    "check-rate-sources-daily": {
        "task": "app.workers.tasks.platform.check_rate_sources_task",
        "schedule": crontab(hour=4, minute=0),
    },
    "cleanup-old-notifications-daily": {
        "task": "app.workers.tasks.platform.cleanup_old_notifications_task",
        "schedule": crontab(hour=2, minute=30),
    },
    # Package 7: messages older than each company's chat.retention_days, for good.
    "sweep-chat-retention-daily": {
        "task": "app.workers.tasks.platform.sweep_chat_retention_task",
        "schedule": crontab(hour=3, minute=15),
    },
    "check-project-budget-alerts-daily": {
        "task": "app.workers.tasks.projects.check_project_budget_alerts_task",
        "schedule": crontab(hour=5, minute=0),
    },
    "notify-probations-due-soon-daily": {
        "task": "app.workers.tasks.hr.notify_probations_due_soon_task",
        "schedule": crontab(hour=6, minute=0),
    },
    "run-approval-turnaround-daily": {
        "task": "app.workers.tasks.platform.run_approval_turnaround_task",
        "schedule": crontab(hour=4, minute=45),
    },
    # Phase 7: close check-ins left open past the shift's automatic check-out time.
    "auto-check-out-hourly": {
        "task": "app.workers.tasks.attendance.auto_check_out_task",
        "schedule": crontab(minute=40),
    },
    # Package UI-03: a calendar reminder fires at the minute it was set for.
    "sweep-calendar-reminders-every-minute": {
        "task": "app.workers.tasks.platform.sweep_calendar_reminders_task",
        "schedule": crontab(),
    },
    # Package 10 (A7): an approved hike becomes a salary revision at its push date and
    # time. Every minute, so "29 August at 10 am" means 10 am; the task is idempotent.
    "push-due-appraisal-hikes-every-minute": {
        "task": "app.workers.tasks.performance.push_due_hikes_task",
        "schedule": crontab(),
    },
    # Package 25 (finding 21): a cycle set to publish automatically is published once
    # its publish period has begun (company time).
    "publish-due-appraisal-cycles-hourly": {
        "task": "app.workers.tasks.performance.publish_due_cycles_task",
        "schedule": crontab(minute=7),
    },
    # Package 19 (A3): a support ticket whose send failed, or was never queued, is tried
    # again every ten minutes, up to five attempts; the super admin sees each failure.
    # Package 21 (O14): a scheduled candidate invite goes out on its day; cancellable
    # until then.
    "send-scheduled-candidate-invites-every-15-minutes": {
        "task": "app.workers.tasks.hr.send_scheduled_candidate_invites_task",
        "schedule": crontab(minute="*/15"),
    },
    "retry-support-deliveries-every-10-minutes": {
        "task": "app.workers.tasks.platform.retry_support_deliveries_task",
        "schedule": crontab(minute="*/10"),
    },
}
