"""The bulk import and export engine's catalogue (phase 6, package 6.6).

Each form lists its CSV columns (with a hint and an example for the download template)
and the permission keys for importing and exporting it, so the Roles and permissions
grid controls import and export per role and per form, separately.

Adding a form is one entry here, plus ``import_row`` (and ``export_rows`` when it can
be exported) on the service that owns the data, which reuses that service's own create
rules. The engine itself (``ImportExportService``) does not change.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

#: A file bigger than this, or with more rows, is refused whole (413 / 422).
MAX_IMPORT_BYTES = 1_000_000
MAX_IMPORT_ROWS = 1000


@dataclass(frozen=True)
class ImportColumn:
    name: str
    label: str
    required: bool
    hint: str
    example: str
    #: A date column is read and written in the company's ``locale.date_format``
    #: (``YYYY-MM-DD`` is also read). Its example is an ISO date, shown in that format.
    is_date: bool = False
    #: Written by the export for the reader and accepted back, but never imported (WP35:
    #: an exported file goes back in unchanged).
    read_only: bool = False


@dataclass(frozen=True)
class ImportForm:
    key: str
    label: str
    import_permission: str
    export_permission: str | None  # None: exported elsewhere, or not at all
    columns: tuple[ImportColumn, ...]
    #: The column that must be unique inside one file.
    unique_column: str | None = None
    note: str = ""


_C = ImportColumn

_FORMS = (
    ImportForm(
        key="departments",
        label="Departments",
        import_permission="hr.import_departments",
        export_permission="hr.export_departments",
        columns=(
            _C("name", "Name", True, "Unique in the company", "Finance"),
            _C("code", "Code", False, "Letters, digits, - or _, up to 20", "FIN"),
            _C(
                "parent_code",
                "Parent department code",
                False,
                "The code of a department that already exists or is earlier in the file",
                "",
            ),
            _C("description", "Description", False, "Up to 1000 characters", ""),
        ),
        unique_column="name",
    ),
    ImportForm(
        key="holidays",
        label="Holidays",
        import_permission="time_leave.import_holidays",
        export_permission="time_leave.export_holidays",
        columns=(
            _C("name", "Name", True, "Up to 150 characters", "Republic Day"),
            _C("date", "Date", True, "", "2027-01-26", is_date=True),
            _C("optional", "Optional holiday", False, "yes or no (default no)", "no"),
            _C(
                "department_code",
                "Only for department",
                False,
                "A department code; empty means the whole company",
                "",
            ),
        ),
    ),
    ImportForm(
        key="employees",
        label="Employees",
        import_permission="hr.import_employees",
        export_permission=None,
        columns=(
            _C(
                "employee_code",
                "Employee code",
                False,
                "Empty adds a new employee; an existing code updates that employee, "
                "changing only the cells that differ (an empty cell changes nothing)",
                "",
            ),
            _C("first_name", "First name", True, "Up to 100 characters", "Asha"),
            _C("last_name", "Last name", False, "Up to 100 characters", "Rao"),
            _C("email", "Work email", True, "Unique in the company", "asha.rao@example.com"),
            _C("hire_date", "Date of joining", True, "", "2026-04-01", is_date=True),
            _C("phone", "Phone", False, "", "9876543210"),
            _C(
                "department_code",
                "Department code",
                False,
                "An existing department's code (or its name when it has no code)",
                "FIN",
            ),
            _C("location", "Work location", False, "An existing location's name or code", ""),
            _C("position", "Job title", False, "Up to 150 characters", "Accountant"),
            _C(
                "level",
                "Grade",
                False,
                "A grade code from Settings, Grades (L1, L2, L3 ship ticked)",
                "L1",
            ),
            _C(
                "employment_type",
                "Employment type",
                False,
                "full_time, part_time, contract, intern or freelancer (default full_time)",
                "full_time",
            ),
            _C(
                "reporting_manager_code",
                "Reporting manager's employee code",
                False,
                "An existing employee",
                "",
            ),
            _C(
                "nationality",
                "Nationality",
                False,
                "A two-letter ISO country code (AE, IN, PK, PH, GB ...); leave empty if unknown",
                "AE",
            ),
            _C("personal_email", "Personal email", False, "", ""),
            _C(
                "status",
                "Status",
                False,
                "Written by the export (active or inactive); ignored on import",
                "",
                read_only=True,
            ),
        ),
        unique_column="email",
        note="Each imported employee is sent an invitation email, as when added by hand. "
        "Export employees from the employee directory.",
    ),
)

FORMS: Mapping[str, ImportForm] = {f.key: f for f in _FORMS}
