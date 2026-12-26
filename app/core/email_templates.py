"""Every email this project sends, in one place. Plain, readable HTML with
a plain-text alternative — no images, no tracking pixels, no external
assets (Spec 9's own spirit: this is a transactional HRMS email, not a
marketing one). A password, token, or OTP appears only in the message
body, never in a subject line (a subject often survives in notification
previews, push banners, and mail server logs even when the body doesn't).
"""

import html
from datetime import UTC, datetime
from decimal import Decimal

from app.core.locale import DEFAULT_DATE_FORMAT, format_date

_STYLE = (
    "font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:15px;"
    "line-height:1.5;color:#1a1d23;max-width:480px;margin:0 auto;padding:24px"
)
_BUTTON_STYLE = (
    "display:inline-block;background:#2f5bea;color:#ffffff;text-decoration:none;"
    "padding:10px 20px;border-radius:6px;font-weight:600"
)


def _wrap_html(body: str) -> str:
    footer = '<p style="color:#8a90a0;font-size:13px;margin-top:32px">EMS</p>'
    return f'<div style="{_STYLE}">{body}{footer}</div>'


def _fmt(dt: datetime, date_format: str = DEFAULT_DATE_FORMAT) -> str:
    # Values read back from the database carry the session's time zone (for
    # example +05:30), so convert before labelling the time as UTC. The date part
    # follows the company's ``locale.date_format``.
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    dt = dt.astimezone(UTC)
    return f"{format_date(dt, date_format)} at {dt.strftime('%H:%M')} UTC"


def employee_invitation_email(
    *,
    first_name: str,
    company_name: str,
    activation_link: str,
    expires_at: datetime,
    date_format: str = DEFAULT_DATE_FORMAT,
) -> tuple[str, str, str]:
    """Route 20/26 — sent instead of returning the raw activation token in
    the API response (that was always an MVP stand-in for this)."""
    subject = f"You're invited to join {company_name} on EMS"
    text = (
        f"Hi {first_name},\n\n"
        f"{company_name} has invited you to set up your EMS account.\n\n"
        f"Activate your account: {activation_link}\n\n"
        f"This link expires {_fmt(expires_at, date_format)}.\n\n"
        "If you weren't expecting this, you can safely ignore this email."
    )
    safe_name = html.escape(first_name)
    safe_company = html.escape(company_name)
    safe_link = html.escape(activation_link, quote=True)
    html_body = _wrap_html(
        f"<p>Hi {safe_name},</p>"
        f"<p>{safe_company} has invited you to set up your EMS account.</p>"
        f'<p><a href="{safe_link}" style="{_BUTTON_STYLE}">Activate your account</a></p>'
        f"<p>This link expires {_fmt(expires_at, date_format)}.</p>"
        "<p>If you weren't expecting this, you can safely ignore this email.</p>"
    )
    return subject, text, html_body


def password_reset_otp_email(*, otp: str, expires_minutes: int) -> tuple[str, str, str]:
    """Route 7 — the Redis-backed OTP (7.9) was already correct; it just had
    nowhere to go."""
    subject = "Your EMS password reset code"
    ignore_line = "If you didn't request this, you can safely ignore this email."
    text = (
        f"Your password reset code is {otp}.\n\n"
        f"It expires in {expires_minutes} minutes.\n\n"
        f"{ignore_line}"
    )
    otp_style = "font-size:28px;font-weight:700;letter-spacing:0.08em"
    safe_otp = html.escape(otp)
    html_body = _wrap_html(
        f'<p>Your password reset code is:</p><p style="{otp_style}">{safe_otp}</p>'
        f"<p>It expires in {expires_minutes} minutes.</p>"
        f"<p>{ignore_line}</p>"
    )
    return subject, text, html_body


def contact_email_verification_email(*, otp: str, expires_minutes: int) -> tuple[str, str, str]:
    """A personal email added under My contacts (package 25 phase 3): the code that proves
    the person owns the address. Sent to that address only."""
    subject = "Confirm your personal email for EMS"
    ignore_line = "If you didn't add this address, you can safely ignore this email."
    text = (
        f"Your verification code is {otp}.\n\n"
        f"Enter it in EMS under My contacts. It expires in {expires_minutes} minutes.\n\n"
        f"{ignore_line}"
    )
    otp_style = "font-size:28px;font-weight:700;letter-spacing:0.08em"
    safe_otp = html.escape(otp)
    html_body = _wrap_html(
        f'<p>Your verification code is:</p><p style="{otp_style}">{safe_otp}</p>'
        f"<p>Enter it in EMS under My contacts. It expires in {expires_minutes} minutes.</p>"
        f"<p>{ignore_line}</p>"
    )
    return subject, text, html_body


def hr_admin_credentials_email(
    *, company_name: str, email: str, temporary_password: str | None = None, login_link: str
) -> tuple[str, str, str]:
    """Route 15 (company approval) — sent upon company approval."""
    subject = f"Your EMS admin account for {company_name} is ready"
    safe_company = html.escape(company_name)
    safe_email = html.escape(email)
    safe_link = html.escape(login_link, quote=True)
    if temporary_password:
        pw_text = (
            f"  Temporary password: {temporary_password}\n\n"
            "You'll be asked to change this password the first time you sign in."
        )
        safe_pw = html.escape(temporary_password)
        pw_html = (
            f"<p>Email: {safe_email}<br>Temporary password: <strong>{safe_pw}</strong></p>"
            "<p>You'll be asked to change this password the first time you sign in.</p>"
        )
    else:
        pw_text = (
            "  Password: [The password chosen during company registration]\n\n"
            "You can log in directly with the password you created."
        )
        pw_html = (
            f"<p>Email: {safe_email}<br>"
            "Password: <em>(The password chosen during company registration)</em></p>"
            "<p>You can sign in immediately with your account password.</p>"
        )

    text = (
        f"{company_name} has been approved on EMS.\n\n"
        f"Sign in at {login_link} with:\n"
        f"  Email: {email}\n"
        f"{pw_text}"
    )
    html_body = _wrap_html(
        f"<p>{safe_company} has been approved on EMS.</p>"
        f'<p>Sign in at <a href="{safe_link}">{safe_link}</a> with:</p>'
        f"{pw_html}"
    )
    return subject, text, html_body


def password_changed_email(*, first_name: str) -> tuple[str, str, str]:
    """Route 6 (change-password) and route 8 (reset-password) — both already
    revoke every other session; this confirms it happened."""
    subject = "Your EMS password was changed"
    signed_out_line = (
        "Your EMS password was just changed, and every other signed-in session was signed out."
    )
    warning = "If this wasn't you, contact your HR admin immediately."
    text = f"Hi {first_name},\n\n{signed_out_line}\n\n{warning}"
    safe_name = html.escape(first_name)
    html_body = _wrap_html(f"<p>Hi {safe_name},</p><p>{signed_out_line}</p><p>{warning}</p>")
    return subject, text, html_body


def leave_decision_email(
    *, first_name: str, status: str, start_date: str, end_date: str, rejection_reason: str | None
) -> tuple[str, str, str]:
    """Route 64 & 65 — matches the in-app notification WP-11 already emits for
    the same event, now also as email."""
    if status == "approved":
        verb = "approved"
    elif status == "cancelled":
        verb = "cancelled"
    else:
        verb = "rejected"
    subject = f"Your leave request was {verb}"
    reason_line = f" Reason: {rejection_reason}" if rejection_reason else ""
    dates = f"from {start_date} to {end_date}"
    text = f"Hi {first_name},\n\nYour leave request {dates} was {verb}.{reason_line}"
    safe_name = html.escape(first_name)
    safe_reason = html.escape(rejection_reason) if rejection_reason else ""
    safe_reason_line = f" Reason: {safe_reason}" if safe_reason else ""
    html_body = _wrap_html(
        f"<p>Hi {safe_name},</p>"
        f"<p>Your leave request {dates} was <strong>{verb}</strong>.{safe_reason_line}</p>"
    )
    return subject, text, html_body


def company_rejected_email(*, company_name: str, rejection_reason: str) -> tuple[str, str, str]:
    """Route 16 (company rejection) — sent upon company rejection."""
    subject = f"Your company registration for {company_name} was not approved"
    text = (
        f"Thank you for your interest in EMS.\n\n"
        f"Unfortunately, your registration for {company_name} was not approved.\n\n"
        f"Reason: {rejection_reason}\n\n"
        f"If you believe this was in error, please contact platform support."
    )
    safe_company = html.escape(company_name)
    safe_reason = html.escape(rejection_reason)
    html_body = _wrap_html(
        f"<p>Thank you for your interest in EMS.</p>"
        f"<p>Unfortunately, your registration for "
        f"<strong>{safe_company}</strong> was not approved.</p>"
        f"<p><strong>Reason:</strong> {safe_reason}</p>"
        f"<p>If you believe this was in error, please contact platform support.</p>"
    )
    return subject, text, html_body


def multi_company_guidance_email() -> tuple[str, str, str]:
    """F4: Guidance email sent when an email matches more than one company
    and no company code was supplied in the forgot-password request."""
    subject = "EMS Password Reset - Company Code Required"
    text = (
        "This email is used in more than one workspace; request again with your company code.\n\n"
        "If you didn't request this, you can safely ignore this email."
    )
    html_body = _wrap_html(
        "<p>This email is used in more than one workspace; "
        "request again with your company code.</p>"
        "<p>If you didn't request this, you can safely ignore this email.</p>"
    )
    return subject, text, html_body


def role_changed_target_email(
    *, company_name: str, new_role: str, previous_role: str
) -> tuple[str, str, str]:
    """Sent to target user after their role has been updated."""
    subject = f"Your role at {company_name} was updated"
    safe_company = html.escape(company_name)
    safe_new = html.escape(new_role)
    safe_prev = html.escape(previous_role)

    text = (
        f"Your role at {company_name} has been changed from {previous_role} to {new_role}.\n\n"
        "For security, your active sessions have been signed out. Please sign in again to continue."
    )
    html_body = _wrap_html(
        f"<p>Your role at <strong>{safe_company}</strong> has been changed from "
        f"<strong>{safe_prev}</strong> to <strong>{safe_new}</strong>.</p>"
        "<p>For security, your active sessions have been signed out. "
        "Please sign in again to continue.</p>"
    )
    return subject, text, html_body


def role_changed_owner_notification_email(
    *,
    company_name: str,
    target_email: str,
    actor_email: str,
    new_role: str,
    previous_role: str,
) -> tuple[str, str, str]:
    """Sent to company owners when a role change occurs that requires owner notification."""
    subject = f"Role change notification for {company_name}"
    safe_company = html.escape(company_name)
    safe_target = html.escape(target_email)
    safe_actor = html.escape(actor_email)
    safe_new = html.escape(new_role)
    safe_prev = html.escape(previous_role)

    text = (
        f"A role change was performed at {company_name}.\n\n"
        f"Actor: {actor_email}\n"
        f"Target user: {target_email}\n"
        f"Previous role: {previous_role}\n"
        f"New role: {new_role}\n"
    )
    html_body = _wrap_html(
        f"<p>A role change was performed at <strong>{safe_company}</strong>.</p>"
        f"<ul>"
        f"<li><strong>Actor:</strong> {safe_actor}</li>"
        f"<li><strong>Target user:</strong> {safe_target}</li>"
        f"<li><strong>Previous role:</strong> {safe_prev}</li>"
        f"<li><strong>New role:</strong> {safe_new}</li>"
        f"</ul>"
    )
    return subject, text, html_body


def payslip_email(
    *,
    first_name: str,
    month_name: str,
    year: int,
    pay_period: str,
    pay_date: str,
    gross_pay: Decimal,
    deductions: Decimal,
    net_pay: Decimal,
    currency: str = "INR",
    payslip_url: str,
) -> tuple[str, str, str]:
    """Route 94 / B1 — Payslip notification email.
    Subject names month & year.
    Body addresses employee by first name, states pay period, net pay, pay date,
    and links to their payslip in the app.
    NEVER includes bank account, PAN, Aadhaar, password or unneeded figures.
    """
    subject = f"Your payslip for {month_name} {year} is ready"
    safe_name = html.escape(first_name)
    safe_month = html.escape(month_name)
    safe_period = html.escape(pay_period)
    safe_pay_date = html.escape(pay_date)
    safe_currency = html.escape(currency)
    safe_url = html.escape(payslip_url, quote=True)

    text = (
        f"Hi {first_name},\n\n"
        f"Your payslip for {month_name} {year} has been processed and is ready to view.\n\n"
        f"Pay Period: {pay_period}\n"
        f"Pay Date: {pay_date}\n"
        f"Gross Pay: {currency} {gross_pay:.2f}\n"
        f"Total Deductions: {currency} {deductions:.2f}\n"
        f"Net Pay: {currency} {net_pay:.2f}\n\n"
        f"View your payslip in EMS: {payslip_url}\n\n"
        "If you have any questions regarding your payslip, please contact HR."
    )

    html_body = _wrap_html(
        f"<p>Hi {safe_name},</p>"
        f"<p>Your payslip for <strong>{safe_month} {year}</strong> "
        f"has been processed and is ready to view.</p>"
        f'<table style="width:100%;border-collapse:collapse;margin:20px 0;font-size:14px;">'
        f'<tr><td style="padding:6px 0;color:#666;">Pay Period:</td>'
        f'<td style="padding:6px 0;font-weight:600;text-align:right;">{safe_period}</td></tr>'
        f'<tr><td style="padding:6px 0;color:#666;">Pay Date:</td>'
        f'<td style="padding:6px 0;font-weight:600;text-align:right;">{safe_pay_date}</td></tr>'
        f'<tr><td style="padding:6px 0;color:#666;">Gross Pay:</td>'
        f'<td style="padding:6px 0;text-align:right;">{safe_currency} {gross_pay:.2f}</td></tr>'
        f'<tr><td style="padding:6px 0;color:#666;">Total Deductions:</td>'
        f'<td style="padding:6px 0;text-align:right;">{safe_currency} {deductions:.2f}</td></tr>'
        f'<tr style="border-top:1px solid #eee;">'
        f'<td style="padding:8px 0;font-weight:600;">Net Pay:</td>'
        f'<td style="padding:8px 0;font-weight:600;font-size:16px;color:#2f5bea;text-align:right;">'
        f"{safe_currency} {net_pay:.2f}</td></tr>"
        f"</table>"
        f'<p style="margin:24px 0;">'
        f'<a href="{safe_url}" style="{_BUTTON_STYLE}">View Payslip</a></p>'
        f'<p style="color:#8a90a0;font-size:13px;">'
        f"If you have any questions regarding your payslip, please contact HR.</p>"
    )
    return subject, text, html_body


def calendar_reminder_email(*, title: str, kind: str, when: str) -> tuple[str, str, str]:
    """9A H6: a calendar reminder, by email as well as in the app."""
    subject = f"Reminder: {title}"
    line = f"{kind.capitalize()} on {when}."
    text = f"Reminder: {title}\n\n{line}\n\nOpen EMS to see your calendar."
    html_body = _wrap_html(
        f"<p><strong>Reminder:</strong> {html.escape(title)}</p><p>{html.escape(line)}</p>"
    )
    return subject, text, html_body
