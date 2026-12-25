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
