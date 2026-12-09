from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import AppError, app_error_handler

sample_app = FastAPI()
sample_app.add_exception_handler(AppError, app_error_handler)


@sample_app.get("/boom")
async def boom():
    raise AppError("boom", code="test_error", status_code=418)


client = TestClient(sample_app)


def test_app_error_handler():
    response = client.get("/boom")
    assert response.status_code == 418
    assert response.json() == {
        "error": {
            "code": "test_error",
            "message": "boom",
        }
    }