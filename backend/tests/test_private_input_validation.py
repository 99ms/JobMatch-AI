import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError, field_validator
from pydantic_core import PydanticCustomError

from app.api.validation import PrivateInputRoute


class NestedInput(BaseModel):
    match_score: str

    @field_validator("match_score")
    @classmethod
    def reject_private_value(cls, value: str) -> str:
        if value.endswith("_VALUE_ERROR"):
            raise ValueError(f"Rejected {value}")
        raise ValidationError.from_exception_data(cls.__name__, [{
            "type": PydanticCustomError(
                value, "Rejected {nested}", {"nested": {"value": value}}
            ),
            "loc": (value,),
            "input": value,
        }])


class RequestBody(BaseModel):
    resume_stats: NestedInput


@pytest.mark.parametrize("marker", ["PRIVATE_MARKER_VALUE_ERROR", "PRIVATE_MARKER_CUSTOM"])
def test_private_route_drops_validator_message_context_and_dynamic_location(marker, caplog):
    test_app = FastAPI()
    router = APIRouter(route_class=PrivateInputRoute)

    @router.post("/validate")
    def submit(body: RequestBody) -> None:
        pytest.fail("Invalid request reached the endpoint")

    test_app.include_router(router)
    with TestClient(test_app) as client:
        response = client.post("/validate", json={"resume_stats": {"match_score": marker}})

    assert response.status_code == 422
    validation_error, = response.json()["detail"]
    assert validation_error["loc"][:3] == ["body", "resume_stats", "match_score"]
    assert set(validation_error["loc"][3:]) <= {"<field>"}
    assert validation_error["type"] == "invalid_value"
    assert validation_error["msg"] == "Invalid value"
    assert marker not in response.text
    assert marker not in caplog.text
