"""WP52 Part C: Every setting in SETTINGS must be reachable from a screen under
frontend/src/modules/settings (unless explicitly allow-listed with a reason)."""

from __future__ import annotations

from pathlib import Path

from app.core.settings_catalogue import SETTINGS

# Keys that genuinely have no settings screen, each with a one-line reason.
ALLOW_LIST: dict[str, str] = {
    "payroll.enabled_letters": "Configured via PayrollTemplatesPage / employee portal settings.",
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
