import redis
from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text

from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import (
    AuditContextMiddleware,
    RequestIDMiddleware,
    SecurityHeadersMiddleware,
)
from app.core.rate_limit import limiter
from app.core.sentry import init_sentry
from app.db.session import SessionLocal
from app.modules.chat.router import router as chat_router
from app.modules.hr.asset_router import router as assets_router
from app.modules.hr.router import (
    clearance_checklist_router,
    departments_router,
    employee_fields_router,
    employees_router,
    groups_router,
    letters_router,
    me_contacts_router,
    people_lists_router,
    people_router,
    profile_changes_router,
)
from app.modules.identity.router import companies_router, users_router
from app.modules.identity.router import router as auth_router
from app.modules.onboarding.router import router as onboarding_router
from app.modules.payroll.payrun_steps_router import payrun_steps_router
from app.modules.payroll.router import (
    adjustments_router,
    annual_earnings_router,
    bank_accounts_router,
    document_templates_router,
    employee_salary_router,
    holds_router,
    overrides_router,
    overtime_router,
    payroll_letters_router,
    payroll_runs_router,
    payslips_router,
    pf_settings_router,
    pt_slabs_router,
    raises_router,
    reimbursements_router,
    salary_certificate_router,
    statutory_config_router,
    statutory_ids_router,
    statutory_rates_router,
    structures_router,
    tax_slabs_router,
    tax_worksheet_router,
)
from app.modules.payroll.router import (
    dashboard_router as payroll_dashboard_router,
)
from app.modules.performance.continuous_router import router as performance_continuous_router
from app.modules.performance.cycle_router import router as performance_cycle_run_router
from app.modules.performance.eval_methods_router import router as eval_methods_router
from app.modules.performance.library_router import router as performance_library_router
from app.modules.performance.methods_router import router as performance_methods_router
from app.modules.performance.router import performance_router
from app.modules.performance.skills_router import router as performance_skills_router
from app.modules.performance.template_router import router as performance_templates_router
from app.modules.platform.router import (
    announcements_router,
    approval_flows_router,
    approval_forms_router,
    approvals_router,
    audit_logs_router,
    calendar_router,
    dashboard_layouts_router,
    dashboard_router,
    documents_router,
    files_router,
    imports_router,
    industry_presets_router,
    notification_events_router,
    notifications_router,
    platform_router,
    regions_router,
    saved_views_router,
    search_router,
    templates_router,
)
from app.modules.platform.router import router as jobs_router
from app.modules.platform.support_router import platform_support_router, support_router
from app.modules.projects.router import router as projects_router
from app.modules.time_leave.router import (
    attendance_policies_router,
    attendance_router,
    holidays_router,
    leave_types_router,
    leave_year_router,
    leaves_router,
    shifts_router,
    work_calendars_router,
)

configure_logging()
init_sentry()

app = FastAPI(
    title=settings.APP_NAME,
    description="HRMS + Payroll + Projects — Multi-Tenant SaaS Platform",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.state.limiter = limiter

# Middleware order matters: add_middleware stacks LIFO, so the LAST one added
# is OUTERMOST — it sees the request first and the response last. This
# mirrors the request lifecycle in Spec 5.1: CORS outermost (so a preflight
# OPTIONS is handled before anything else runs) -> rate limit -> request-id.
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(AuditContextMiddleware)
app.add_middleware(RequestIDMiddleware)
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,  # explicit list from config — never "*" (9.7)
    allow_origin_regex=(
        r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$"
    ),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "X-Request-ID",
        "X-Requested-With",
    ],
)

register_exception_handlers(app)

# Every route lives under /api/v1 (Spec 6.9) — set once, here, not per-router.
app.include_router(auth_router, prefix=settings.API_V1_PREFIX)
app.include_router(companies_router, prefix=settings.API_V1_PREFIX)
app.include_router(users_router, prefix=settings.API_V1_PREFIX)
app.include_router(departments_router, prefix=settings.API_V1_PREFIX)
app.include_router(employees_router, prefix=settings.API_V1_PREFIX)
app.include_router(groups_router, prefix=settings.API_V1_PREFIX)
app.include_router(approval_forms_router, prefix=settings.API_V1_PREFIX)
app.include_router(approval_flows_router, prefix=settings.API_V1_PREFIX)
app.include_router(approvals_router, prefix=settings.API_V1_PREFIX)
app.include_router(templates_router, prefix=settings.API_V1_PREFIX)
app.include_router(imports_router, prefix=settings.API_V1_PREFIX)
app.include_router(notification_events_router, prefix=settings.API_V1_PREFIX)
app.include_router(profile_changes_router, prefix=settings.API_V1_PREFIX)
app.include_router(letters_router, prefix=settings.API_V1_PREFIX)
app.include_router(clearance_checklist_router, prefix=settings.API_V1_PREFIX)
app.include_router(me_contacts_router, prefix=settings.API_V1_PREFIX)
app.include_router(people_router, prefix=settings.API_V1_PREFIX)
app.include_router(people_lists_router, prefix=settings.API_V1_PREFIX)
app.include_router(employee_fields_router, prefix=settings.API_V1_PREFIX)
app.include_router(attendance_router, prefix=settings.API_V1_PREFIX)
app.include_router(shifts_router, prefix=settings.API_V1_PREFIX)
app.include_router(holidays_router, prefix=settings.API_V1_PREFIX)
app.include_router(leave_types_router, prefix=settings.API_V1_PREFIX)
app.include_router(leaves_router, prefix=settings.API_V1_PREFIX)
app.include_router(attendance_policies_router, prefix=settings.API_V1_PREFIX)
app.include_router(work_calendars_router, prefix=settings.API_V1_PREFIX)
app.include_router(leave_year_router, prefix=settings.API_V1_PREFIX)
app.include_router(jobs_router, prefix=settings.API_V1_PREFIX)
app.include_router(dashboard_router, prefix=settings.API_V1_PREFIX)
app.include_router(audit_logs_router, prefix=settings.API_V1_PREFIX)
app.include_router(notifications_router, prefix=settings.API_V1_PREFIX)
app.include_router(industry_presets_router, prefix=settings.API_V1_PREFIX)
app.include_router(structures_router, prefix=settings.API_V1_PREFIX)
app.include_router(employee_salary_router, prefix=settings.API_V1_PREFIX)
app.include_router(statutory_config_router, prefix=settings.API_V1_PREFIX)
app.include_router(statutory_rates_router, prefix=settings.API_V1_PREFIX)
app.include_router(pt_slabs_router, prefix=settings.API_V1_PREFIX)
app.include_router(tax_slabs_router, prefix=settings.API_V1_PREFIX)
app.include_router(tax_worksheet_router, prefix=settings.API_V1_PREFIX)
app.include_router(annual_earnings_router, prefix=settings.API_V1_PREFIX)
app.include_router(salary_certificate_router, prefix=settings.API_V1_PREFIX)
app.include_router(bank_accounts_router, prefix=settings.API_V1_PREFIX)
app.include_router(payroll_runs_router, prefix=settings.API_V1_PREFIX)
app.include_router(payroll_dashboard_router, prefix=settings.API_V1_PREFIX)
app.include_router(payrun_steps_router, prefix=settings.API_V1_PREFIX)
app.include_router(document_templates_router, prefix=settings.API_V1_PREFIX)
app.include_router(statutory_ids_router, prefix=settings.API_V1_PREFIX)
app.include_router(pf_settings_router, prefix=settings.API_V1_PREFIX)
app.include_router(payroll_letters_router, prefix=settings.API_V1_PREFIX)
app.include_router(adjustments_router, prefix=settings.API_V1_PREFIX)
app.include_router(holds_router, prefix=settings.API_V1_PREFIX)
app.include_router(overrides_router, prefix=settings.API_V1_PREFIX)
app.include_router(overtime_router, prefix=settings.API_V1_PREFIX)
app.include_router(raises_router, prefix=settings.API_V1_PREFIX)
app.include_router(payslips_router, prefix=settings.API_V1_PREFIX)
app.include_router(reimbursements_router, prefix=settings.API_V1_PREFIX)
app.include_router(performance_router, prefix=settings.API_V1_PREFIX)
app.include_router(eval_methods_router, prefix=settings.API_V1_PREFIX)
app.include_router(projects_router, prefix=settings.API_V1_PREFIX)
app.include_router(announcements_router, prefix=settings.API_V1_PREFIX)
app.include_router(files_router, prefix=settings.API_V1_PREFIX)
app.include_router(documents_router, prefix=settings.API_V1_PREFIX)
app.include_router(search_router, prefix=settings.API_V1_PREFIX)
app.include_router(regions_router, prefix=settings.API_V1_PREFIX)
app.include_router(platform_router, prefix=settings.API_V1_PREFIX)
app.include_router(saved_views_router, prefix=settings.API_V1_PREFIX)
app.include_router(dashboard_layouts_router, prefix=settings.API_V1_PREFIX)
app.include_router(calendar_router, prefix=settings.API_V1_PREFIX)
app.include_router(performance_templates_router, prefix=settings.API_V1_PREFIX)
app.include_router(performance_cycle_run_router, prefix=settings.API_V1_PREFIX)
app.include_router(performance_continuous_router, prefix=settings.API_V1_PREFIX)
app.include_router(performance_library_router, prefix=settings.API_V1_PREFIX)
app.include_router(performance_skills_router, prefix=settings.API_V1_PREFIX)
app.include_router(performance_methods_router, prefix=settings.API_V1_PREFIX)
app.include_router(assets_router, prefix=settings.API_V1_PREFIX)
app.include_router(chat_router, prefix=settings.API_V1_PREFIX)
app.include_router(support_router, prefix=settings.API_V1_PREFIX)
app.include_router(platform_support_router, prefix=settings.API_V1_PREFIX)
app.include_router(onboarding_router, prefix=settings.API_V1_PREFIX)

# One client, reused across requests (redis-py pools connections internally).
# Short timeouts so a dead Redis makes /health fail fast, not hang.
_redis_client = redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)


@app.get("/health")
def health_check(response: Response) -> dict:
    """200 only when the app, PostgreSQL and Redis are all reachable, with a
    per-dependency breakdown and the app version (16.4). Hosting platforms
    use this for restarts, so it must be honest — never a hardcoded "ok".
    """
    checks: dict[str, str] = {}

    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # noqa: BLE001 — a health check must not crash on a dead dependency
        checks["database"] = f"error: {exc}"

    try:
        _redis_client.ping()
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["redis"] = f"error: {exc}"

    healthy = all(value == "ok" for value in checks.values())
    response.status_code = status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ok" if healthy else "unavailable",
        "version": app.version,
        "environment": settings.ENVIRONMENT,
        "checks": checks,
    }
