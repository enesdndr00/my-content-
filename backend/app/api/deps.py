from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import ALGORITHM
from app.models.user import PlanType, User

FREEMIUM_MONTHLY_ANALYSIS_LIMIT = 5

_QUOTA_DETAIL = (
    "Freemium paketinizde aylık 5 analiz hakkınız doldu. "
    "Yeni analiz için Pro pakete yükseltmeniz gerekiyor."
)

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/auth/login",
    auto_error=False,
)


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Oturumunuz geçersiz veya süresi dolmuş. Lütfen tekrar giriş yapın.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token or not settings.SECRET_KEY:
        raise credentials_error
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload.get("sub"))
    except (JWTError, ValueError, TypeError):
        raise credentials_error
    user = db.get(User, user_id)
    if user is None:
        raise credentials_error
    return user


def check_analysis_quota(user: User) -> None:
    """Freemium planda aylık 5 analizden fazlasını engeller. Pro sınırsızdır."""
    plan = user.plan_type.value if isinstance(user.plan_type, PlanType) else str(user.plan_type)
    if plan == PlanType.PRO.value:
        return
    if user.monthly_analysis_count >= FREEMIUM_MONTHLY_ANALYSIS_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=_QUOTA_DETAIL,
        )
