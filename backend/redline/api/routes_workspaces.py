from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..billing import METRICS
from ..db import AuditLog, Membership, UsageEvent, User, Workspace, get_db
from .auth import current_user, membership
from .schemas import MemberIn, MemberOut, RoleIn, WorkspaceIn, WorkspaceOut

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


def audit(db: Session, workspace_id: str, user: User, action: str, target_type: str, target_id: str, **meta) -> None:
    db.add(AuditLog(workspace_id=workspace_id, user_id=user.id, action=action, target_type=target_type,
                    target_id=target_id, meta=meta))


@router.post("", response_model=WorkspaceOut, status_code=201)
def create_workspace(body: WorkspaceIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ws = Workspace(name=body.name.strip())
    db.add(ws)
    db.flush()
    db.add(Membership(workspace_id=ws.id, user_id=user.id, role="owner"))
    audit(db, ws.id, user, "workspace.created", "workspace", ws.id)
    db.commit()
    return WorkspaceOut(id=ws.id, name=ws.name, role="owner")


@router.get("/{workspace_id}/members", response_model=list[MemberOut])
def list_members(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, workspace_id)
    rows = db.execute(
        select(Membership, User).join(User, User.id == Membership.user_id).where(Membership.workspace_id == workspace_id)
        .order_by(Membership.created_at)
    ).all()
    return [MemberOut(user_id=u.id, email=u.email, name=u.name, role=m.role, joined_at=m.created_at) for m, u in rows]


@router.post("/{workspace_id}/members", response_model=MemberOut, status_code=201)
def add_member(workspace_id: str, body: MemberIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, workspace_id, "owner")
    target = db.scalars(select(User).where(User.email == body.email.lower())).first()
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No Redline account uses that email. Ask them to sign up first.")
    exists = db.scalars(select(Membership).where(Membership.workspace_id == workspace_id, Membership.user_id == target.id)).first()
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already a member")
    m = Membership(workspace_id=workspace_id, user_id=target.id, role=body.role)
    db.add(m)
    audit(db, workspace_id, user, "member.added", "user", target.id, role=body.role)
    db.commit()
    return MemberOut(user_id=target.id, email=target.email, name=target.name, role=m.role, joined_at=m.created_at)


def _owner_count(db: Session, workspace_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Membership).where(
        Membership.workspace_id == workspace_id, Membership.role == "owner")) or 0


@router.patch("/{workspace_id}/members/{user_id}", response_model=MemberOut)
def change_role(workspace_id: str, user_id: str, body: RoleIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, workspace_id, "owner")
    m = db.scalars(select(Membership).where(Membership.workspace_id == workspace_id, Membership.user_id == user_id)).first()
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    if m.role == "owner" and body.role != "owner" and _owner_count(db, workspace_id) <= 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A workspace needs at least one owner")
    old = m.role
    m.role = body.role
    audit(db, workspace_id, user, "member.role_changed", "user", user_id, old=old, new=body.role)
    db.commit()
    target = db.get(User, user_id)
    return MemberOut(user_id=target.id, email=target.email, name=target.name, role=m.role, joined_at=m.created_at)


@router.delete("/{workspace_id}/members/{user_id}", status_code=204)
def remove_member(workspace_id: str, user_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, workspace_id, "owner")
    m = db.scalars(select(Membership).where(Membership.workspace_id == workspace_id, Membership.user_id == user_id)).first()
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    if m.role == "owner" and _owner_count(db, workspace_id) <= 1:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A workspace needs at least one owner")
    db.delete(m)
    audit(db, workspace_id, user, "member.removed", "user", user_id)
    db.commit()


@router.get("/{workspace_id}/usage")
def usage(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, workspace_id)
    totals = dict(db.execute(
        select(UsageEvent.metric, func.sum(UsageEvent.quantity)).where(UsageEvent.workspace_id == workspace_id)
        .group_by(UsageEvent.metric)
    ).all())
    events = db.scalars(select(UsageEvent).where(UsageEvent.workspace_id == workspace_id)
                        .order_by(UsageEvent.occurred_at.desc()).limit(100)).all()
    pending = db.scalar(select(func.count()).select_from(UsageEvent).where(
        UsageEvent.workspace_id == workspace_id, UsageEvent.sent_at.is_(None))) or 0
    from ..config import get_settings

    return {
        "meterline_configured": bool(get_settings().meterline_url),
        "pending_events": pending,
        "totals": [{"metric": k, "label": METRICS.get(k, k), "quantity": round(totals.get(k, 0) or 0, 6)} for k in METRICS],
        "events": [{"id": e.id, "metric": e.metric, "quantity": e.quantity, "properties": e.properties,
                    "occurred_at": e.occurred_at, "sent_at": e.sent_at} for e in events],
    }


@router.get("/{workspace_id}/audit")
def audit_log(workspace_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    membership(db, user, workspace_id)
    rows = db.execute(
        select(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id)
        .where(AuditLog.workspace_id == workspace_id).order_by(AuditLog.created_at.desc()).limit(200)
    ).all()
    return [{"id": a.id, "action": a.action, "target_type": a.target_type, "target_id": a.target_id, "meta": a.meta,
             "user_email": email, "created_at": a.created_at} for a, email in rows]
