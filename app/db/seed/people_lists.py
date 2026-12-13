"""Per-company people lists (work prompt 24): designations, grades and employment
types. Each company starts with these rows ticked (active); the owner unticks what it
does not need, renames freely and adds its own. Seeded when a company is approved or a
workspace is created, and by migration c4d8e2f6a1b3 for companies that already exist.

``normalize_title`` is the one matching rule for free text: the migration's backfill
and the service (an employee saved with a title as text) use it, so "Sr. Manager",
"Senior Manager" and "sr manager" land on one designation.
"""

import re
import uuid

from sqlalchemy.orm import Session

#: Titles in display order. A designation is tied to a department only when the owner
#: sets one.
DEFAULT_DESIGNATIONS: tuple[str, ...] = (
    # Engineering
    "Software Engineer",
    "Senior Software Engineer",
    "Lead Engineer",
    "Engineering Manager",
    "QA Engineer",
    "DevOps Engineer",
    "Data Analyst",
    "Data Scientist",
    "Product Manager",
    "UI/UX Designer",
    "Technical Architect",
    "Chief Technology Officer",
    # Sales
    "Sales Executive",
    "Senior Sales Executive",
    "Sales Manager",
    "Business Development Executive",
    "Business Development Manager",
    "Account Manager",
    "Key Account Manager",
    # Human resources
    "HR Executive",
    "HR Manager",
    "Talent Acquisition Specialist",
    "HR Business Partner",
    # Finance
    "Accountant",
    "Senior Accountant",
    "Finance Manager",
    "Payroll Executive",
    "Chief Financial Officer",
    # Operations
    "Operations Executive",
    "Operations Manager",
    "Office Administrator",
    "Customer Support Executive",
    "Team Lead",
    "Project Manager",
    "General Manager",
    # Marketing
    "Marketing Executive",
    "Marketing Manager",
    "Content Writer",
    "Digital Marketing Specialist",
    # Leadership
    "Chief Executive Officer",
)

#: (name, code) in explicit order, lowest first. Grades are a hook other modules will
#: read (salary ranges, leave entitlement), so the order is stored, never alphabetical.
#: The three shipped codes are the L1/L2/L3 every employee already carries in
#: ``Employee.level`` and that the notice-period defaults are keyed by; a grade the
#: owner adds takes the 30-day notice fallback until notice defaults learn grades.
DEFAULT_GRADES: tuple[tuple[str, str], ...] = (
    ("Junior", "L1"),
    ("Mid level", "L2"),
    ("Senior", "L3"),
)

#: (name, code, pay category). The category is how payroll treats the type (hourly
#: for contract and freelancer, today's rules unchanged); the owner may change it.
DEFAULT_EMPLOYMENT_TYPES: tuple[tuple[str, str, str], ...] = (
    ("Full time", "full_time", "full_time"),
    ("Part time", "part_time", "part_time"),
    ("Contract", "contract", "contract"),
    ("Intern", "intern", "intern"),
    ("Freelancer", "freelancer", "freelancer"),
    ("Consultant", "consultant", "contract"),
    ("Apprentice", "apprentice", "intern"),
)

_ABBREVIATIONS = {
    "sr": "senior",
    "snr": "senior",
    "jr": "junior",
    "jnr": "junior",
    "mgr": "manager",
    "asst": "assistant",
    "asst.": "assistant",
    "exec": "executive",
    "engg": "engineer",
    "eng": "engineer",
    "dev": "developer",
}


def normalize_title(value: str) -> str:
    """The matching key for a job title: lower case, punctuation and repeated spaces
    removed, '&' read as 'and', common abbreviations spelled out. Two titles with the
    same key are the same job."""
    text = value.strip().lower().replace("&", " and ")
    text = re.sub(r"[.,;:()'\"]", " ", text)
    text = re.sub(r"[-_/]", " ", text)
    words = [_ABBREVIATIONS.get(w, w) for w in text.split()]
    return " ".join(words)


def seed_people_lists(db: Session, company_id: uuid.UUID) -> None:
    """Give one company the shipped lists. Skips any list the company already has rows
    in, so it is safe to call twice. The caller commits."""
    from app.modules.hr.models import Designation, EmploymentTypeOption, Grade

    if db.query(Designation.id).filter(Designation.company_id == company_id).first() is None:
        for order, title in enumerate(DEFAULT_DESIGNATIONS):
            db.add(
                Designation(company_id=company_id, name=title, display_order=order, is_active=True)
            )
    if db.query(Grade.id).filter(Grade.company_id == company_id).first() is None:
        for order, (name, code) in enumerate(DEFAULT_GRADES):
            db.add(
                Grade(
                    company_id=company_id,
                    name=name,
                    code=code,
                    display_order=order,
                    is_active=True,
                )
            )
    if (
        db.query(EmploymentTypeOption.id)
        .filter(EmploymentTypeOption.company_id == company_id)
        .first()
        is None
    ):
        for order, (name, code, category) in enumerate(DEFAULT_EMPLOYMENT_TYPES):
            db.add(
                EmploymentTypeOption(
                    company_id=company_id,
                    name=name,
                    code=code,
                    category=category,
                    display_order=order,
                    is_active=True,
                )
            )
    db.flush()
