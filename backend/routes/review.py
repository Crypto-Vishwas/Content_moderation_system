"""Moderator review queue and decisions (moderators only)."""

from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.database import crud
from backend.database.connection import get_db
from backend.database.models import User
from backend.database.schemas import ReviewDecisionIn, ReviewItemOut
from backend.deps import require_moderator

router = APIRouter(prefix="/review", tags=["review"])


@router.get("/queue", response_model=List[ReviewItemOut])
def queue(limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
          moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    return crud.list_review_queue(db, limit=limit, offset=offset)


@router.get("/history", response_model=List[ReviewItemOut])
def history(limit: int = Query(50, ge=1, le=500),
            moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    return crud.list_review_history(db, limit=limit)


@router.post("/{review_id}/decision", response_model=ReviewItemOut)
def decide(review_id: int, body: ReviewDecisionIn,
           moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    return crud.decide_review(db, review_id, moderator.id, body.decision, body.note)
