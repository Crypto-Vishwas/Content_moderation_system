"""Messages: list, dashboard counts, Gmail sync and warning decisions."""

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.database import crud
from backend.database.connection import get_db
from backend.database.constants import MessageStatus, Severity
from backend.database.models import User
from backend.database.schemas import DashboardCounts, MessageOut, WarningDecisionIn
from backend.deps import classifier_dependency, get_current_user, get_gmail_client
from backend.services.moderation_service import sync_mailbox

router = APIRouter(prefix="/messages", tags=["messages"])


@router.get("", response_model=List[MessageOut])
def list_messages(status: Optional[MessageStatus] = None, severity: Optional[Severity] = None,
                  limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crud.list_messages(db, user.id, status=status.value if status else None,
                              severity=severity.value if severity else None, limit=limit, offset=offset)


@router.get("/stats", response_model=DashboardCounts)
def stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crud.dashboard_counts(db, user.id)


@router.post("/sync")
def sync(user: User = Depends(get_current_user), db: Session = Depends(get_db),
         gmail=Depends(get_gmail_client), classify=Depends(classifier_dependency)):
    return sync_mailbox(db, user.id, gmail, classify)


@router.post("/{message_id}/warning-decision", response_model=MessageOut)
def warning_decision(message_id: int, body: WarningDecisionIn,
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return crud.apply_warning_decision(db, user.id, message_id, allow=body.allow)
