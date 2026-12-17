import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.crud import commit_or_conflict
from app.api.dependencies import CurrentUser, DatabaseSession, require_approver
from app.api.ownership import owned_application, owned_approval, owned_approval_predicate, owned_email
from app.db.models.activity import ActivityEvent
from app.db.models.application import Application
from app.db.models.approval import Approval
from app.db.models.approval_audit import ApprovalAudit
from app.db.models.email import EmailMessage
from app.db.models.user import User
from app.schemas.approval import (
    ApprovalAuditRead,
    ApprovalDecision,
    ApprovalRead,
    ApprovalRevocation,
)
from app.schemas.common import Page

router = APIRouter(tags=["approvals"])


def _record_request(db: DatabaseSession, approval: Approval, user) -> Approval:
    db.add(approval)
    db.flush()
    db.add(
        ApprovalAudit(
            approval_id=approval.id,
            event="requested",
            actor=user.email,
            actor_user_id=user.id,
            from_status=None,
            to_status="pending",
        )
    )
    return approval


@router.post(
    "/applications/{application_id}/approval-requests",
    response_model=ApprovalRead,
    status_code=status.HTTP_201_CREATED,
)
def request_application_approval(application_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    application = owned_application(db, application_id, user.id)
    pending = db.scalar(
        select(Approval.id).where(
            Approval.application_id == application_id, Approval.status == "pending"
        )
    )
    if pending is not None:
        raise HTTPException(409, "An approval request is already pending")
    if application.status not in {"draft", "rejected"}:
        raise HTTPException(409, "Application is not ready for an approval request")

    approval = _record_request(
        db,
        Approval(application_id=application_id, action="application_submit", requested_by=user.email,
                 requested_by_user_id=user.id), user,
    )
    application.status = "pending_approval"
    db.add(ActivityEvent(application_id=application_id, event_type="approval_requested", details="Application approval requested"))
    commit_or_conflict(db, "Could not create application approval request")
    return db.scalar(
        select(Approval).options(selectinload(Approval.audit_events)).where(Approval.id == approval.id)
    )


@router.post(
    "/emails/{email_id}/approval-requests",
    response_model=ApprovalRead,
    status_code=status.HTTP_201_CREATED,
)
def request_email_approval(email_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    email = owned_email(db, email_id, user.id)
    application = db.get(Application, email.application_id)
    if application is None or application.deleted_at is not None:
        raise HTTPException(409, "Email belongs to an archived application")
    pending = db.scalar(
        select(Approval.id).where(Approval.email_id == email_id, Approval.status == "pending")
    )
    if pending is not None:
        raise HTTPException(409, "An approval request is already pending")
    if email.status != "draft":
        raise HTTPException(409, "Email is not ready for an approval request")

    approval = _record_request(
        db, Approval(email_id=email_id, action="email_send", requested_by=user.email,
                     requested_by_user_id=user.id), user
    )
    email.status = "pending_approval"
    db.add(ActivityEvent(application_id=email.application_id, event_type="email_approval_requested", details="Email approval requested"))
    commit_or_conflict(db, "Could not create email approval request")
    return db.scalar(
        select(Approval).options(selectinload(Approval.audit_events)).where(Approval.id == approval.id)
    )


@router.get("/approvals", response_model=Page[ApprovalRead])
def list_approvals(
    db: DatabaseSession,
    user: CurrentUser,
    approval_status: str | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    query = select(Approval).where(owned_approval_predicate(user.id))
    if approval_status:
        query = query.where(Approval.status == approval_status)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.options(selectinload(Approval.audit_events))
        .order_by(Approval.requested_at.desc()).offset(skip).limit(limit)
    ).all()
    return Page(items=items, total=total, skip=skip, limit=limit)


@router.get("/approvals/{approval_id}", response_model=ApprovalRead)
def get_approval(approval_id: uuid.UUID, db: DatabaseSession, user: CurrentUser):
    approval = db.scalar(
        select(Approval).options(selectinload(Approval.audit_events)).where(
            Approval.id == approval_id, owned_approval_predicate(user.id)
        )
    )
    if approval is None:
        raise HTTPException(404, "Approval not found")
    return approval


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalRead)
def decide_approval(approval_id: uuid.UUID, payload: ApprovalDecision, db: DatabaseSession,
                    user: User = Depends(require_approver)):
    approval = owned_approval(db, approval_id, user.id)
    if approval.status != "pending":
        raise HTTPException(409, "Approval has already been decided")

    old_status = approval.status
    approval.status = payload.decision
    approval.decided_by = user.email
    approval.decided_by_user_id = user.id
    approval.decision_reason = payload.reason
    approval.decided_at = func.now()
    db.add(
        ApprovalAudit(
            approval_id=approval.id,
            event="decision",
            actor=user.email,
            actor_user_id=user.id,
            from_status=old_status,
            to_status=payload.decision,
            reason=payload.reason,
        )
    )

    if approval.application_id is not None:
        application = db.get(Application, approval.application_id)
        if application is None or application.deleted_at is not None:
            raise HTTPException(409, "Archived application approval cannot be decided")
        application.status = "approved" if payload.decision == "approved" else "draft"
        db.add(
            ActivityEvent(
                application_id=application.id,
                event_type=f"application_{payload.decision}",
                details=payload.reason or "Approval decision recorded",
            )
        )
    else:
        email = db.get(EmailMessage, approval.email_id)
        if email is None or email.deleted_at is not None:
            raise HTTPException(409, "Archived email approval cannot be decided")
        email.status = "approved" if payload.decision == "approved" else "draft"
        db.add(
            ActivityEvent(
                application_id=email.application_id,
                event_type=f"email_{payload.decision}",
                details=payload.reason or "Approval decision recorded",
            )
        )

    commit_or_conflict(db, "Could not record approval decision")
    return db.scalar(
        select(Approval).options(selectinload(Approval.audit_events)).where(Approval.id == approval_id)
    )


@router.post("/approvals/{approval_id}/revoke", response_model=ApprovalRead)
def revoke_approval(approval_id: uuid.UUID, payload: ApprovalRevocation, db: DatabaseSession,
                    user: User = Depends(require_approver)):
    approval = owned_approval(db, approval_id, user.id)
    if approval.status not in {"pending", "approved"}:
        raise HTTPException(409, "This approval can no longer be revoked")

    old_status = approval.status
    approval.status = "revoked"
    approval.decided_by = user.email
    approval.decided_by_user_id = user.id
    approval.decision_reason = payload.reason
    approval.decided_at = func.now()
    if approval.application_id is not None:
        application = db.get(Application, approval.application_id)
        if application is None or application.submitted_at is not None or application.status == "submitted":
            raise HTTPException(409, "Submitted application approval cannot be revoked")
        if application.deleted_at is None:
            application.status = "draft"
        db.add(
            ActivityEvent(
                application_id=application.id,
                event_type="application_approval_revoked",
                details=payload.reason,
            )
        )
    else:
        email = db.get(EmailMessage, approval.email_id)
        if email is None or email.sent_at is not None or email.status == "sent":
            raise HTTPException(409, "Sent email approval cannot be revoked")
        if email.deleted_at is None:
            email.status = "draft"
        db.add(
            ActivityEvent(
                application_id=email.application_id,
                event_type="email_approval_revoked",
                details=payload.reason,
            )
        )
    db.add(
        ApprovalAudit(
            approval_id=approval.id,
            event="revoked",
            actor=user.email,
            actor_user_id=user.id,
            from_status=old_status,
            to_status="revoked",
            reason=payload.reason,
        )
    )
    commit_or_conflict(db, "Could not revoke approval")
    return db.scalar(
        select(Approval).options(selectinload(Approval.audit_events)).where(Approval.id == approval_id)
    )


@router.get("/approvals/{approval_id}/audit", response_model=Page[ApprovalAuditRead])
def list_approval_audit(
    approval_id: uuid.UUID,
    db: DatabaseSession,
    user: CurrentUser,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
):
    owned_approval(db, approval_id, user.id)
    query = select(ApprovalAudit).where(ApprovalAudit.approval_id == approval_id)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(query.order_by(ApprovalAudit.occurred_at.asc()).offset(skip).limit(limit)).all()
    return Page(items=items, total=total, skip=skip, limit=limit)
