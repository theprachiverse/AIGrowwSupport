from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.privacy import PIILeakError, assert_clean
from app.privacy.errors import install_error_handlers

from .util import FAKE_PAN


class Body(BaseModel):
    qty: int


def _client() -> TestClient:
    app = FastAPI()
    install_error_handlers(app)

    @app.post("/qty")
    def qty(body: Body) -> dict[str, int]:
        return {"qty": body.qty}

    @app.post("/edit")
    def edit(payload: dict[str, str]) -> dict[str, str]:
        assert_clean(payload["body"], what="edited draft")
        return {"ok": "yes"}

    return TestClient(app)


def test_validation_error_does_not_echo_the_input():
    res = _client().post("/qty", json={"qty": FAKE_PAN})
    assert res.status_code == 422
    assert FAKE_PAN not in res.text
    assert "input" not in res.text
    detail = res.json()["detail"][0]
    assert set(detail) == {"loc", "msg", "type"}


def test_pii_leak_error_becomes_422_with_types_only():
    res = _client().post("/edit", json={"body": f"call 9876543210 and {FAKE_PAN}"})
    assert res.status_code == 422
    assert FAKE_PAN not in res.text and "9876543210" not in res.text
    assert "PAN" in res.json()["detail"]


def test_clean_edit_passes():
    assert _client().post("/edit", json={"body": "The exit load is 1%."}).status_code == 200


def test_pii_leak_error_is_a_value_error():
    assert issubclass(PIILeakError, ValueError)
