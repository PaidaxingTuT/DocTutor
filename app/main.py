# app/main.py
from fastapi import FastAPI

from app.core.errors import AppError, app_error_handler
from app.core.log import setup_logging
from app.routers import health, rag

setup_logging()
app = FastAPI()

app.add_exception_handler(AppError, app_error_handler)
app.include_router(health.router)
app.include_router(rag.router)

@app.get("/")
async def root():
    return {"message": "Hello World"}



