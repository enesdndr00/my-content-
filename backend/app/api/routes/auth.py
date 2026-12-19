from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, quota_snapshot, sync_quota_period
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.analysis import QuotaStatus
from app.schemas.auth import LoginRequest, MeResponse, RegisterRequest, TokenResponse, UserPublic

router = APIRouter()

_INVALID_LOGIN = "E-posta veya şifre hatalı."
_EMAIL_TAKEN = "Bu e-posta adresiyle kayıtlı bir hesap zaten var."
_MISSING_KEY = "Giriş yapılandırması eksik. Yöneticiyle iletişime geçin."


def _require_signing_key() -> None:
    if not settings.SECRET_KEY:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=_MISSING_KEY,
        )


def _token_response(user: User) -> TokenResponse:
    _require_signing_key()
    return TokenResponse(
        access_token=create_access_token(str(user.id)),
        user=UserPublic.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    _require_signing_key()
    existing = db.scalar(select(User.id).where(User.email == body.email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_EMAIL_TAKEN)

    user = User(
        email=body.email,
        hashed_password=hash_password(body.password),
        company_name=body.company_name,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_EMAIL_TAKEN)
    db.refresh(user)
    return _token_response(user)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    _require_signing_key()
    user = db.scalar(select(User).where(User.email == body.email))
    hashed = user.hashed_password if user is not None else DUMMY_PASSWORD_HASH
    if user is None or not verify_password(body.password, hashed):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=_INVALID_LOGIN,
        )
    return _token_response(user)


@router.get("/me", response_model=MeResponse)
def me(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MeResponse:
    sync_quota_period(db, current_user)
    return MeResponse(
        **UserPublic.model_validate(current_user).model_dump(),
        quota=QuotaStatus(**quota_snapshot(current_user)),
    )
