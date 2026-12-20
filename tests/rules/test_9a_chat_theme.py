"""9A G5: each person picks their own chat theme from a fixed set; it is theirs alone."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conftest import TenantContext
from tests.rules.test_50_chat import _make_emp_user

S = "/api/v1/chat/settings"


def test_plain_until_chosen_then_kept_per_person(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, h1 = _make_emp_user(db, company_a.company_id, "TH-1")
    _, h2 = _make_emp_user(db, company_a.company_id, "TH-2")
    assert client.get(S, headers=h1).json() == {"theme": "plain"}
    res = client.put(S, headers=h1, json={"theme": "dusk"})
    assert res.status_code == 200, res.text
    assert res.json() == {"theme": "dusk"}
    assert client.get(S, headers=h1).json() == {"theme": "dusk"}
    # Someone else's choice is untouched.
    assert client.get(S, headers=h2).json() == {"theme": "plain"}
    # Changing it again updates the one row.
    assert client.put(S, headers=h1, json={"theme": "grid"}).json() == {"theme": "grid"}
    assert client.get(S, headers=h1).json() == {"theme": "grid"}


def test_only_supplied_themes_are_accepted(
    client: TestClient, db: Session, company_a: TenantContext
):
    _, h = _make_emp_user(db, company_a.company_id, "TH-3")
    for bad in ("galaxy", "", "PLAIN", "https://example.com/bg.png"):
        assert client.put(S, headers=h, json={"theme": bad}).status_code == 422
    assert client.get(S, headers=h).json() == {"theme": "plain"}


def test_needs_an_employee_profile(client: TestClient, company_a: TenantContext):
    # A user with no employee profile has no chat, so no chat settings.
    assert client.get(S, headers=company_a.hr_headers).status_code == 404
    assert client.put(S, headers=company_a.hr_headers, json={"theme": "mint"}).status_code == 404
