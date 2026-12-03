from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db import get_db

router = APIRouter()


class Health(BaseModel):
    status: str
    database: bool


@router.get("/health", response_model=Health)
def health(db: Session = Depends(get_db)) -> Health:
    """Tells the front end that the API is up and whether it can reach the database."""
    try:
        db.execute(text("SELECT 1"))
        database_ok = True
    except SQLAlchemyError:
        database_ok = False
    return Health(status="ok", database=database_ok)
