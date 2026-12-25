"""Package 19 Part A: support tickets (SETTINGS_SPEC S46–S52).

What this file proves, in the order of "what done looks like":
1. a company admin raises a ticket and no response a company admin can call carries the
   destination email or phone, masked or not (S47, A3);
2. the super admin sets the destination and template once, for every company, and a
   per-company override takes precedence (S48, S49);
3. an unresolved placeholder renders empty (S50);
4. a company admin cannot reach the platform support routes: 404 (S52);
5. a failed send keeps the ticket, shows the failure to the super admin, and is retried (A3);
6. another tenant's ticket is 404, for a read and for a write (S51);
plus: secrets never reach the outbound message, and both limited routes answer 429.
"""

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app.core.email as email_module
from app.core.time import utcnow
from app.db.rls import bind_tenant_to_session
from app.modules.platform.models import SupportTicket
from app.modules.platform.support_service import SupportDeliveryService

API = "/api/v1"
PLATFORM_EMAIL = "helpdesk-default@product.example"
PLATFORM_PHONE = "+91 80 4000 1111"
VIP_EMAIL = "vip-desk@product.example"
VIP_PHONE = "+91 80 4000 2222"
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00"
    b"\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture(autouse=True)
def _deliver_inline(db: Session, monkeypatch: pytest.MonkeyPatch):
    """The worker's send, run in the test's own session (never the real broker)."""
    import app.modules.platform.support_service as svc

    def run(ticket_id: uuid.UUID) -> None:
        saved = db.info.get("tenant")
        bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
        try:
            SupportDeliveryService(db).deliver(ticket_id)
        finally:
            if saved is not None:
                bind_tenant_to_session(db, *saved)

    monkeypatch.setattr(svc, "_queue_delivery", run)


def _raise(client: TestClient, headers: dict, **extra) -> dict:
    data = {
        "subject": extra.pop("subject", "Payslip will not open"),
        "description": extra.pop("description", "Clicking Download on March does nothing."),
        "category": extra.pop("category", "problem"),
    }
    r = client.post(f"{API}/support/tickets", data=data, headers=headers, **extra)
    assert r.status_code == 201, r.text
    return r.json()


def _configure(client: TestClient, sa: dict, **body) -> dict:
    payload = {"email": PLATFORM_EMAIL, "phone": PLATFORM_PHONE, **body}
    r = client.put(f"{API}/platform/support/config", json=payload, headers=sa)
    assert r.status_code == 200, r.text
    return r.json()


def _sent_to(address: str) -> list[dict]:
    return [m for m in email_module.console_outbox if m["to"] == address]


# -- 1. the admin never sees where a ticket goes -------------------------------------


def test_raising_a_ticket_and_no_company_response_names_the_destination(
    client: TestClient, company_a, super_admin_headers
):
    _configure(client, super_admin_headers)
    r = client.put(
        f"{API}/platform/support/config/companies/{company_a.company_id}",
        json={"email": VIP_EMAIL, "phone": VIP_PHONE},
        headers=super_admin_headers,
    )
    assert r.status_code == 200, r.text

    h = company_a.hr_headers
    r = client.post(
        f"{API}/support/tickets",
        data={
            "subject": "Payslip will not open",
            "description": "Nothing happens.",
            "category": "problem",
        },
        files=[("files", ("screen.png", PNG, "image/png"))],
        headers=h,
    )
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["reference"] == "T-00001"
    assert created["status"] == "open"
    assert [a["file_name"] for a in created["attachments"]] == ["screen.png"]
    tid = created["id"]

    responses = [
        r.text,
        client.get(f"{API}/support/categories", headers=h).text,
        client.get(f"{API}/support/tickets", headers=h).text,
        client.get(f"{API}/support/tickets/{tid}", headers=h).text,
        client.post(
            f"{API}/support/tickets/{tid}/messages", json={"body": "Any news?"}, headers=h
        ).text,
    ]
    for body in responses:
        for secret in (
            VIP_EMAIL,
            VIP_PHONE,
            PLATFORM_EMAIL,
            PLATFORM_PHONE,
            "vip-desk",
            "helpdesk",
        ):
            assert secret not in body
        for field in ("destination", "delivery", '"email"', '"phone"'):
            assert field not in body
    # It did go somewhere: the company's own override.
    assert len(_sent_to(VIP_EMAIL)) == 1


def test_employees_and_managers_cannot_raise_tickets(client: TestClient, company_a):
    for headers in (company_a.employee_headers, company_a.manager_headers):
        r = client.post(
            f"{API}/support/tickets",
            data={"subject": "x", "description": "y", "category": "other"},
            headers=headers,
        )
        assert r.status_code == 403


def test_a_ticket_needs_a_known_category(client: TestClient, company_a):
    r = client.post(
        f"{API}/support/tickets",
        data={"subject": "x", "description": "y", "category": "gossip"},
        headers=company_a.hr_headers,
    )
    assert r.status_code == 422


def test_ticket_numbers_count_up_per_company(client: TestClient, company_a, company_b):
    assert _raise(client, company_a.hr_headers)["number"] == 1
    assert _raise(client, company_a.hr_headers)["number"] == 2
    assert _raise(client, company_b.hr_headers)["number"] == 1


# -- 2. set once, applies everywhere; an override wins ---------------------------------


def test_platform_default_applies_to_every_company_and_an_override_wins(
    client: TestClient, company_a, company_b, super_admin_headers
):
    _configure(client, super_admin_headers)
    _raise(client, company_a.hr_headers)
    _raise(client, company_b.hr_headers)
    assert len(_sent_to(PLATFORM_EMAIL)) == 2

    client.put(
        f"{API}/platform/support/config/companies/{company_b.company_id}",
        json={"email": VIP_EMAIL},
        headers=super_admin_headers,
    )
    _raise(client, company_a.hr_headers)
    _raise(client, company_b.hr_headers)
    assert len(_sent_to(PLATFORM_EMAIL)) == 3
    assert len(_sent_to(VIP_EMAIL)) == 1

    # Removing the override puts company B back on the platform default.
    r = client.delete(
        f"{API}/platform/support/config/companies/{company_b.company_id}",
        headers=super_admin_headers,
    )
    assert r.status_code == 200 and r.json()["overrides"] == []
    _raise(client, company_b.hr_headers)
    assert len(_sent_to(PLATFORM_EMAIL)) == 4


def test_the_template_fills_company_actor_category_subject_body_and_ticket_id(
    client: TestClient, company_a, super_admin_headers
):
    _configure(
        client,
        super_admin_headers,
        subject_template="{{ ticket_id }} from {{ company }}",
        body_template="{{ actor }} | {{ category }} | {{ subject }} | {{ body }}",
    )
    _raise(client, company_a.hr_headers, subject="Late payslip", description="March is missing.")
    [mail] = _sent_to(PLATFORM_EMAIL)
    assert mail["subject"] == "T-00001 from Company A"
    actor = f"hr_admin@{company_a.company_id}.test"
    assert mail["text_body"].startswith(
        f"{actor} | Something is not working | Late payslip | March is missing."
    )


# -- 3. an unresolved placeholder renders empty ----------------------------------------


def test_an_unresolved_placeholder_renders_empty_in_the_sent_message_and_the_preview(
    client: TestClient, company_a, super_admin_headers
):
    template = "Hi {{ nobody }}{{ Company }}{{ company.name }}! {{ subject }}"
    _configure(client, super_admin_headers, subject_template=template, body_template=template)
    _raise(client, company_a.hr_headers, subject="Help")
    [mail] = _sent_to(PLATFORM_EMAIL)
    assert mail["subject"] == "Hi ! Help"
    assert mail["text_body"] == "Hi ! Help"
    r = client.post(
        f"{API}/platform/support/config/preview",
        json={"subject_template": template, "body_template": template},
        headers=super_admin_headers,
    )
    assert r.status_code == 200
    assert "{{" not in r.json()["subject"] and "{{" not in r.json()["body"]


# -- 4. the platform screens are not reachable by a company admin -----------------------


PLATFORM_CALLS = [
    ("GET", "/platform/support/config", None),
    ("PUT", "/platform/support/config", {"email": "x@y.test"}),
    ("PUT", "/platform/support/config/companies/{cid}", {"email": "x@y.test"}),
    ("DELETE", "/platform/support/config/companies/{cid}", None),
    ("POST", "/platform/support/config/preview", {"subject_template": "", "body_template": ""}),
    ("GET", "/platform/support/tickets", None),
    ("GET", "/platform/support/tickets/{tid}", None),
    ("POST", "/platform/support/tickets/{tid}/messages", {"body": "hi"}),
    ("PUT", "/platform/support/tickets/{tid}/status", {"status": "closed"}),
    ("POST", "/platform/support/tickets/{tid}/retry", None),
]


@pytest.mark.parametrize(("method", "path", "body"), PLATFORM_CALLS)
def test_a_company_admin_gets_404_on_every_platform_support_route(
    client: TestClient, company_a, super_admin_headers, method: str, path: str, body
):
    _configure(client, super_admin_headers)
    ticket = _raise(client, company_a.hr_headers)
    url = API + path.format(cid=company_a.company_id, tid=ticket["id"])
    r = client.request(method, url, json=body, headers=company_a.hr_headers)
    assert r.status_code == 404, (method, path, r.status_code)
    assert PLATFORM_EMAIL not in r.text
    # Nothing changed behind the 404.
    cfg = client.get(f"{API}/platform/support/config", headers=super_admin_headers).json()
    assert cfg["platform"]["email"] == PLATFORM_EMAIL
    assert cfg["overrides"] == []


# -- 5. a failed send keeps the ticket, is visible, and is retried ---------------------


def test_a_failed_send_keeps_the_ticket_shows_the_failure_and_is_retried(
    client: TestClient, db: Session, company_a, super_admin_headers, monkeypatch
):
    _configure(client, super_admin_headers)
    real_send = email_module.send_email

    def broken(**_kwargs):
        raise email_module.TransientEmailError("SMTP down for key=abc123")

    monkeypatch.setattr(email_module, "send_email", broken)
    ticket = _raise(client, company_a.hr_headers)

    # The company still has its ticket.
    mine = client.get(f"{API}/support/tickets", headers=company_a.hr_headers).json()
    assert [t["id"] for t in mine] == [ticket["id"]]

    # The super admin sees the failure, without the provider's words (they can echo a key).
    failed = client.get(
        f"{API}/platform/support/tickets",
        params={"delivery_status": "failed"},
        headers=super_admin_headers,
    ).json()
    assert [t["id"] for t in failed] == [ticket["id"]]
    assert failed[0]["delivery_attempts"] == 1
    assert "TransientEmailError" in failed[0]["delivery_error"]
    assert "abc123" not in failed[0]["delivery_error"]

    # Not due again yet: the sweep leaves it.
    bind_tenant_to_session(db, company_id=None, is_platform_admin=True)
    monkeypatch.setattr(email_module, "send_email", real_send)
    assert SupportDeliveryService(db).retry_due() == 0

    # Ten minutes later the sweep sends it.
    row = db.get(SupportTicket, uuid.UUID(ticket["id"]))
    assert row is not None
    row.last_attempt_at = utcnow() - timedelta(minutes=11)
    db.commit()
    assert SupportDeliveryService(db).retry_due() == 1
    db.refresh(row)
    assert (row.delivery_status, row.delivery_attempts, row.delivery_error) == ("sent", 2, None)
    assert len(_sent_to(PLATFORM_EMAIL)) == 1


def test_no_address_configured_marks_the_ticket_failed_not_lost(
    client: TestClient, company_a, super_admin_headers
):
    ticket = _raise(client, company_a.hr_headers)
    detail = client.get(
        f"{API}/platform/support/tickets/{ticket['id']}", headers=super_admin_headers
    ).json()
    assert detail["delivery_status"] == "failed"
    assert "No support email" in detail["delivery_error"]


def test_the_super_admin_can_retry_by_hand_and_a_sent_ticket_is_not_sent_twice(
    client: TestClient, company_a, super_admin_headers
):
    ticket = _raise(client, company_a.hr_headers)  # no address yet: failed
    _configure(client, super_admin_headers)
    r = client.post(
        f"{API}/platform/support/tickets/{ticket['id']}/retry", headers=super_admin_headers
    )
    assert r.status_code == 200 and r.json()["delivery_status"] == "sent"
    again = client.post(
        f"{API}/platform/support/tickets/{ticket['id']}/retry", headers=super_admin_headers
    )
    assert again.status_code == 409
    assert len(_sent_to(PLATFORM_EMAIL)) == 1


# -- 6. tenant isolation -----------------------------------------------------------------


def test_another_tenants_ticket_is_404_for_read_and_write(client: TestClient, company_a, company_b):
    ticket = _raise(client, company_a.hr_headers)
    b = company_b.hr_headers
    assert client.get(f"{API}/support/tickets/{ticket['id']}", headers=b).status_code == 404
    r = client.post(
        f"{API}/support/tickets/{ticket['id']}/messages", json={"body": "hi"}, headers=b
    )
    assert r.status_code == 404
    assert client.get(f"{API}/support/tickets", headers=b).json() == []
    # And A's thread is untouched.
    detail = client.get(
        f"{API}/support/tickets/{ticket['id']}", headers=company_a.hr_headers
    ).json()
    assert detail["messages"] == []


def test_messages_are_isolated_too(client: TestClient, db: Session, company_a, company_b):
    """support_ticket_messages has its own RLS policy: B's session cannot see A's rows."""
    from sqlalchemy import select

    from app.modules.platform.models import SupportTicketMessage

    ticket = _raise(client, company_a.hr_headers)
    client.post(
        f"{API}/support/tickets/{ticket['id']}/messages",
        json={"body": "hi"},
        headers=company_a.hr_headers,
    )
    bind_tenant_to_session(db, company_id=company_b.company_id, is_platform_admin=False)
    assert db.scalars(select(SupportTicketMessage)).all() == []
    assert db.scalars(select(SupportTicket)).all() == []
    bind_tenant_to_session(db, company_id=company_a.company_id, is_platform_admin=False)
    assert len(db.scalars(select(SupportTicketMessage)).all()) == 1


# -- the thread --------------------------------------------------------------------------


def test_support_replies_show_in_the_companys_thread_as_support_not_a_person(
    client: TestClient, company_a, super_admin_headers
):
    ticket = _raise(client, company_a.hr_headers)
    tid = ticket["id"]
    r = client.post(
        f"{API}/platform/support/tickets/{tid}/messages",
        json={"body": "We are looking into it."},
        headers=super_admin_headers,
    )
    assert r.status_code == 200 and r.json()["status"] == "in_progress"
    client.put(
        f"{API}/platform/support/tickets/{tid}/status",
        json={"status": "resolved"},
        headers=super_admin_headers,
    )
    detail = client.get(f"{API}/support/tickets/{tid}", headers=company_a.hr_headers).json()
    assert detail["status"] == "resolved"
    assert [(m["side"], m["author"], m["body"]) for m in detail["messages"]] == [
        ("support", None, "We are looking into it.")
    ]
    # A company reply reopens a resolved ticket; a closed one takes no reply.
    reopened = client.post(
        f"{API}/support/tickets/{tid}/messages",
        json={"body": "Still broken"},
        headers=company_a.hr_headers,
    )
    assert reopened.json()["status"] == "open"
    client.put(
        f"{API}/platform/support/tickets/{tid}/status",
        json={"status": "closed"},
        headers=super_admin_headers,
    )
    closed = client.post(
        f"{API}/support/tickets/{tid}/messages", json={"body": "?"}, headers=company_a.hr_headers
    )
    assert closed.status_code == 409


# -- A3: no secret in the outbound message -----------------------------------------------


def test_secrets_and_identifiers_never_reach_the_outbound_message_or_the_stored_ticket(
    client: TestClient, db: Session, company_a, super_admin_headers
):
    _configure(client, super_admin_headers)
    leaky = (
        "My password: Hunter2! and token=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abcdefghijk "
        "PAN ABCDE1234F Aadhaar 1234 5678 9012 account 50100123456789 card ****1234"
    )
    ticket = _raise(client, company_a.hr_headers, subject="password=Hunter2!", description=leaky)
    [mail] = _sent_to(PLATFORM_EMAIL)
    for value in (
        "Hunter2",
        "eyJhbGci",
        "ABCDE1234F",
        "1234 5678 9012",
        "50100123456789",
        "****1234",
    ):
        assert value not in mail["subject"]
        assert value not in mail["text_body"]
        assert value not in mail["html_body"]
        assert (
            value
            not in client.get(
                f"{API}/support/tickets/{ticket['id']}", headers=company_a.hr_headers
            ).text
        )
    assert "[removed]" in mail["text_body"]


# -- rate limits -------------------------------------------------------------------------


def test_raising_tickets_is_rate_limited(client: TestClient, limits_on, company_a):
    codes = [
        client.post(
            f"{API}/support/tickets",
            data={"subject": "s", "description": "d", "category": "other"},
            headers=company_a.hr_headers,
        ).status_code
        for _ in range(12)
    ]
    assert codes.index(429) == 10, codes


def test_replying_is_rate_limited(client: TestClient, limits_on, company_a):
    tid = str(uuid.uuid4())  # not a ticket: refused after the limiter counts it
    codes = [
        client.post(
            f"{API}/support/tickets/{tid}/messages",
            json={"body": "x"},
            headers=company_a.hr_headers,
        ).status_code
        for _ in range(32)
    ]
    assert codes.index(429) == 30, codes
