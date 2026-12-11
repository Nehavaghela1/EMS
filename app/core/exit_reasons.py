"""Exit reasons as a fixed list (phase 6, offboarding), so attrition can be reported on.

The list itself is fixed in the product; a company chooses which reasons it offers
(setting ``hr.exit_reasons``) and whether a reason is required
(``hr.exit_reason_required``). The free-text reason stays alongside as a note.
"""

from __future__ import annotations

from collections.abc import Mapping

#: code -> (kind, label). Resignations use ``voluntary`` codes, terminations
#: ``involuntary`` ones.
EXIT_REASONS: Mapping[str, tuple[str, str]] = {
    "better_opportunity": ("voluntary", "Better job opportunity"),
    "compensation": ("voluntary", "Pay and benefits"),
    "career_growth": ("voluntary", "Career growth"),
    "relocation": ("voluntary", "Relocation"),
    "higher_studies": ("voluntary", "Higher studies"),
    "personal_family": ("voluntary", "Personal or family reasons"),
    "health": ("voluntary", "Health"),
    "work_environment": ("voluntary", "Work environment"),
    "manager_relationship": ("voluntary", "Relationship with manager"),
    "retirement": ("voluntary", "Retirement"),
    "other_voluntary": ("voluntary", "Other"),
    "performance": ("involuntary", "Performance"),
    "misconduct": ("involuntary", "Misconduct"),
    "redundancy": ("involuntary", "Redundancy or restructuring"),
    "contract_end": ("involuntary", "End of contract"),
    "absconding": ("involuntary", "Absconding"),
    "other_involuntary": ("involuntary", "Other"),
}
