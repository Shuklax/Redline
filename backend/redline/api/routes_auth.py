from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import Membership, User, Workspace, get_db
from .auth import COOKIE, current_user, hash_password, issue_token, verify_password
from .schemas import LoginIn, SignupIn, UserOut, WorkspaceOut

router = APIRouter(prefix="/auth", tags=["auth"])


def user_out(db: Session, user: User) -> UserOut:
    rows = db.execute(
        select(Workspace, Membership.role).join(Membership).where(Membership.user_id == user.id).order_by(Workspace.created_at)
    ).all()
    return UserOut(id=user.id, email=user.email, name=user.name,
                   workspaces=[WorkspaceOut(id=w.id, name=w.name, role=role) for w, role in rows])


def _set_cookie(resp: Response, user: User) -> None:
    s = get_settings()
    resp.set_cookie(COOKIE, issue_token(user.id), httponly=True, samesite="lax", secure=s.cookie_secure,
                    max_age=s.jwt_ttl_hours * 3600, path="/")


@router.post("/signup", response_model=UserOut, status_code=201)
def signup(body: SignupIn, resp: Response, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalars(select(User).where(User.email == email)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    ws = Workspace(name=f"{body.name.strip().split()[0]}'s workspace")
    db.add_all([user, ws])
    db.flush()
    db.add(Membership(workspace_id=ws.id, user_id=user.id, role="owner"))
    db.commit()
    _set_cookie(resp, user)
    return user_out(db, user)


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, resp: Response, db: Session = Depends(get_db)):
    user = db.scalars(select(User).where(User.email == body.email.lower())).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    _set_cookie(resp, user)
    return user_out(db, user)


@router.post("/logout", status_code=204)
def logout(resp: Response):
    resp.delete_cookie(COOKIE, path="/")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_out(db, user)
