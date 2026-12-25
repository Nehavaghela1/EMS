"""WP52 Part C: Every setting in SETTINGS must be reachable from a screen under
frontend/src/modules/settings (unless explicitly allow-listed with a reason)."""

from __future__ import annotations

from pathlib import Path

from app.core.settings_catalogue import SETTINGS

# Keys that genuinely have no settings screen, each with a one-line reason.
ALLOW_LIST: dict[str, str] = {
    "payroll.enabled_letters": "Configured via PayrollTemplatesPage / employee portal settings.",
    # No hand-written page names these keys: the settings engine draws them from the
    # catalogue (box "people"). The unrouted pages that named them were removed as dead
    # duplicates on the dedupe branch.
    "profile.self_edit_contacts": "Settings engine: /settings/box/people/profile_self_service.",
    "profile.max_personal_emails": "Settings engine: /settings/box/people/profile_self_service.",
    "profile.max_phones": "Settings engine: /settings/box/people/profile_self_service.",
    "profile.self_editable_fields": "Settings engine: /settings/box/people/profile_self_service.",
    "profile.photo_updated_by": "Settings engine: /settings/box/people/profile_self_service.",
    "privacy.birthday": "Settings engine: /settings/box/people/privacy.",
    "privacy.work_anniversary": "Settings engine: /settings/box/people/privacy.",
    "privacy.mobile_number": "Settings engine: /settings/box/people/privacy.",
    "privacy.search_by_mobile": "Settings engine: /settings/box/people/privacy.",
    # Package 19: every payslip template option and the template assignment (with its
    # location / department / employment type overrides) are drawn by the settings
    # engine from the catalogue, and the template screen links there.
    **{
        key: "Settings engine: /settings/box/payroll_documents/payslip_templates."
        for key in SETTINGS
        if key.startswith("payslip_template.") or key == "payroll.payslip_template"
    },
    # Package 21: box 3 (Onboarding) is drawn by the settings engine from the catalogue;
    # the onboarding templates screen links to its pre_joining page for the overrides.
    **{
        key: "Settings engine: /settings/box/onboarding/<page>."
        for key in SETTINGS
        if key.startswith("onboarding.")
    },
    # Package 23: the nine remaining boxes are drawn by the settings engine from the
    # catalogue; no hand-written page names these keys.
    **{
        key: f"Settings engine: /settings/box/{SETTINGS[key].box}/{SETTINGS[key].page}."
        for key in (
            "locale.week_start_day",
            "locale.number_format",
            "locale.currency_display",
            "org_chart.max_levels",
            "org_chart.node_details",
            "hr.duplicate_check",
            "hr.duplicate_match_on",
            "payroll.min_net_pay_floor",
            "payroll.recovery_max_instalments",
            "payroll.bonus_remainder_default",
            "payroll.unlock_window",
            "payroll.unlock_requires_approval",
            "assets.recovery_basis",
            "assets.recovery_percent",
            "assets.salary_recovery_instalments",
            "assets.return_photos",
            "notifications.read_retention_days",
            "notifications.quiet_hours_enabled",
            "notifications.quiet_hours_start",
            "notifications.quiet_hours_end",
            "notifications.quiet_days",
            "documents.letter_numbering",
            "documents.letter_number_prefix",
            "documents.letter_number_reset",
            "documents.letter_number_digits",
            "chat.group_creation",
            "chat.edit_window_minutes",
            "chat.delete_window_minutes",
            "chat.allowed_themes",
            "security.password_min_length",
            "security.password_expiry_days",
            "security.lockout_attempts",
            "security.lockout_minutes",
            "security.session_days",
            "security.max_sessions",
            "security.ip_allowlist",
            "data.mask_bank_visible",
            "data.mask_pan_visible",
            "data.mask_aadhaar_visible",
        )
    },
    # Package 22: the shift roster rules and boxes 5, 7 and 13 are drawn by the settings
    # engine from the catalogue; no hand-written page names these keys.
    **{
        key: f"Settings engine: /settings/box/{SETTINGS[key].box}/{SETTINGS[key].page}."
        for key in (
            "shift.roster_change_mode",
            "shift.published_change_by",
            "shift.publish_ahead_days",
            "shift.min_rest_hours",
            "shift.max_consecutive_days",
            "shift.swap_approval",
            "shift.swap_same_department",
            "shift.night_window_start",
            "shift.night_window_end",
            "shift.night_allowance_min_hours",
            "attendance.regularization_max_age_days",
            "attendance.regularizations_per_month",
            "attendance.missed_punch_pay",
            "leave.backdate_days",
            "leave.half_day",
            "calendar.celebration_days_ahead",
            "calendar.birthdays",
            "calendar.anniversaries",
        )
    },
}


def test_every_setting_key_is_reachable_in_frontend_settings():
    settings_dir = Path("frontend/src/modules/settings")
    all_text = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in settings_dir.rglob("*")
        if p.is_file() and p.suffix in {".ts", ".tsx"}
    )

    unreachable = [key for key in SETTINGS if key not in ALLOW_LIST and key not in all_text]

    assert not unreachable, f"Unreachable settings keys ({len(unreachable)}): {unreachable}"
