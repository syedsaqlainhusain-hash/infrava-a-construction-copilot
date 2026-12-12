"""Sign-in."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, EmailStr

from app.api.deps import CurrentUser
from app.auth import AuthError, authenticate, create_token

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    name: str
    email: str


class MeOut(BaseModel):
    user_id: str
    company_id: str
    name: str
    email: str


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn) -> LoginOut:
    try:
        principal = authenticate(str(body.email), body.password)
    except AuthError as exc:
        # 401 with the adapter's deliberately vague message: it does not say
        # whether the account exists.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return LoginOut(
        access_token=create_token(principal), name=principal.name, email=principal.email
    )


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser) -> MeOut:
    return MeOut(
        user_id=str(user.user_id),
        company_id=str(user.company_id),
        name=user.name,
        email=user.email,
    )
