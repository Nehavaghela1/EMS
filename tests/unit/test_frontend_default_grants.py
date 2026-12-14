"""The frontend test fixture of default grants matches the permission catalogue.

Frontend page tests sign in users with ``defaultGrants(role)`` from
``frontend/src/test-utils/defaultGrants.ts``: what ``/auth/me`` returns as ``grants``
for that role under the default matrix. If the catalogue changes and that file does
not, frontend tests would pass against grants no real user has.
"""

import json
import re
from pathlib import Path

from app.core.permission_catalogue import CATALOGUE_DATA

FIXTURE = (
    Path(__file__).resolve().parents[2] / "frontend" / "src" / "test-utils" / "defaultGrants.ts"
)


def _expected() -> dict[str, dict[str, dict[str, str]]]:
    roles: dict[str, dict[str, dict[str, str]]] = {}
    for key, (_label, defaults) in CATALOGUE_DATA.items():
        for role, (level, scope) in defaults.items():
            if level.value == "none":
                continue
            roles.setdefault(role.value, {})[key] = {
                "level": level.value,
                "scope": scope.value,
                "mode": "default",
            }
    return roles


def test_frontend_default_grants_match_the_catalogue() -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    match = re.search(r"DEFAULT_GRANTS: Record<string, Grants> = (\{.*?\n\});", text, re.S)
    assert match, "DEFAULT_GRANTS object not found in defaultGrants.ts"
    assert json.loads(match.group(1)) == _expected()
