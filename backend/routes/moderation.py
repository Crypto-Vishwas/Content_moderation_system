"""Manual analysis, contact preferences and audit logs."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import crud
from backend.database.connection import get_db
from backend.database.constants import LogEvent, UserRole
from backend.database.models import User
from backend.database.schemas import ModerationLogOut, PreferenceOut, PreferencesUpdate
from backend.deps import classifier_dependency, get_current_user
from backend.services.moderation_service import analyze_text

router = APIRouter(tags=["moderation"])


class ModerateIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=50_000)
    sender: Optional[str] = None


class ModerateOut(BaseModel):
    toxicity_score: Optional[float]
    severity: str
    action: str
    model_version: Optional[str]
    exempted: bool


@router.post("/moderate", response_model=ModerateOut)
def moderate(body: ModerateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
             classify=Depends(classifier_dependency)):
    return analyze_text(db, user.id, body.text, body.sender, classify)


@router.get("/preferences", response_model=List[PreferenceOut])
def get_preferences(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crud.list_preferences(db, user.id)


@router.put("/preferences", response_model=List[PreferenceOut])
def put_preferences(body: PreferencesUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crud.replace_preferences(db, user.id, [p.model_dump() for p in body.preferences])


@router.get("/moderation/logs", response_model=List[ModerationLogOut])
def logs(event: Optional[LogEvent] = None, message_id: Optional[int] = None,
         limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0),
         user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Moderators see everyone's audit trail; users see their own.
    scope = None if user.role == UserRole.MODERATOR.value else user.id
    return crud.list_logs(db, scope, event=event.value if event else None, message_id=message_id,
                          limit=limit, offset=offset)
