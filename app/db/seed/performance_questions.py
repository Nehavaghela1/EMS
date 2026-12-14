"""The question bank every company starts with (work prompt 26).

Grouped by competency. The obvious questions ship ticked (active); the rest ship
unticked so the owner can switch them on. Each row: competency, text, answer type,
who answers it, ticked.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

DEFAULT_QUESTIONS: tuple[tuple[str, str, str, str, bool], ...] = (
    (
        "Delivery",
        "Delivers agreed work on time and to the expected quality.",
        "rating",
        "both",
        True,
    ),
    ("Delivery", "Plans work and flags risks to deadlines early.", "rating", "both", True),
    ("Delivery", "Met every goal agreed for this cycle.", "yes_no", "manager", False),
    ("Collaboration", "Works well with colleagues across teams.", "rating", "both", True),
    ("Collaboration", "Shares knowledge and helps others succeed.", "rating", "both", True),
    ("Collaboration", "Handles disagreement constructively.", "rating", "both", False),
    ("Ownership", "Takes responsibility for outcomes, not just tasks.", "rating", "both", True),
    ("Ownership", "Solves problems without waiting to be asked.", "rating", "both", True),
    ("Ownership", "Looks for ways to improve how the team works.", "rating", "both", False),
    ("Communication", "Communicates clearly in writing and in person.", "rating", "both", True),
    ("Communication", "Keeps stakeholders informed of progress.", "rating", "both", True),
    ("Communication", "Listens and responds well to feedback.", "rating", "both", False),
    ("Leadership", "Sets direction and motivates others.", "rating", "manager", False),
    ("Leadership", "Develops and coaches the people around them.", "rating", "manager", False),
    (
        "Leadership",
        "What should this person keep doing, and what should change?",
        "text",
        "both",
        True,
    ),
)


def seed_performance_questions(db: Session, company_id: uuid.UUID) -> int:
    """Seed the bank for one company. Idempotent: a company that has ever had a
    question (even a deleted one) is left alone. Returns the rows added. No commit."""
    from app.modules.performance.models import PerformanceQuestion

    exists = db.scalar(
        select(PerformanceQuestion.id).where(PerformanceQuestion.company_id == company_id).limit(1)
    )
    if exists is not None:
        return 0
    for order, (competency, text, answer_type, applies_to, ticked) in enumerate(
        DEFAULT_QUESTIONS, start=1
    ):
        root = uuid.uuid4()
        db.add(
            PerformanceQuestion(
                id=root,
                company_id=company_id,
                root_id=root,
                version=1,
                is_current=True,
                text=text,
                competency=competency,
                answer_type=answer_type,
                applies_to=applies_to,
                display_order=order,
                is_active=ticked,
            )
        )
    db.flush()
    return len(DEFAULT_QUESTIONS)
