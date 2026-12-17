from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConfigurationError


def commit_or_conflict(db: Session, detail: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=detail) from exc
    except ConfigurationError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503, detail="Sensitive-data encryption is not configured"
        ) from exc
