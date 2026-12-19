from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import ALGORITHM
from app.models.user import PlanType, User

FREEMIUM_MONTHLY_ANALYSIS_LIMIT = 5
# Türkiye 2016'dan beri yaz saati uygulamıyor; ay sınırı sabit UTC+3 ile belirlenir.
_TR_TZ = timezone(timedelta(hours=3))

_QUOTA_DETAIL = (
    "Freemium paketinizde aylık 5 analiz hakkınız doldu. "
    "Yeni analiz için Pro pakete yükseltmeniz gerekiyor."
)

# Arayüz paket yükseltme penceresini yalnızca bu başlığı taşıyan 403 yanıtlarında açar.
QUOTA_EXCEEDED_HEADERS = {"X-Quota-Exceeded": "true"}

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


def _is_pro(user: User) -> bool:
    plan = user.plan_type.value if isinstance(user.plan_type, PlanType) else str(user.plan_type)
    return plan == PlanType.PRO.value


def check_analysis_quota(user: User) -> None:
    """Freemium planda aylık 5 analizden fazlasını engeller. Pro sınırsızdır."""
    if _is_pro(user):
        return
    if user.monthly_analysis_count >= FREEMIUM_MONTHLY_ANALYSIS_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=_QUOTA_DETAIL,
            headers=QUOTA_EXCEEDED_HEADERS,
        )


def current_quota_period(now: datetime | None = None) -> str:
    """Türkiye saatine göre 'YYYY-AA' biçiminde kota dönemi."""
    moment = now or datetime.now(_TR_TZ)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(_TR_TZ).strftime("%Y-%m")


def _reset_stale_period(db: Session, user_id: int, period: str) -> bool:
    result = db.execute(
        update(User)
        .where(
            User.id == user_id,
            or_(User.quota_period.is_(None), User.quota_period != period),
        )
        .values(monthly_analysis_count=0, quota_period=period)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount > 0


def sync_quota_period(db: Session, user: User) -> None:
    """Yeni ay başladıysa analiz sayacını sıfırlar ve kaydeder."""
    period = current_quota_period()
    if user.quota_period == period:
        return
    if _reset_stale_period(db, user.id, period):
        db.commit()
    db.refresh(user)


def consume_analysis_quota(db: Session, user: User) -> bool:
    """Sayaç +1. Freemium sınırı aşılacaksa artırmaz ve False döner. Commit çağırana aittir."""
    for _ in range(2):
        period = current_quota_period()
        stmt = update(User).where(User.id == user.id, User.quota_period == period)
        if not _is_pro(user):
            stmt = stmt.where(User.monthly_analysis_count < FREEMIUM_MONTHLY_ANALYSIS_LIMIT)
        result = db.execute(
            stmt.values(monthly_analysis_count=User.monthly_analysis_count + 1).execution_options(
                synchronize_session=False
            )
        )
        if result.rowcount == 1:
            return True
        # Ay, istek sürerken değişmiş olabilir: dönemi yenileyip bir kez daha dene.
        if not _reset_stale_period(db, user.id, period):
            return False
    return False


def quota_snapshot(user: User) -> dict[str, int | str | None]:
    used = user.monthly_analysis_count or 0
    if _is_pro(user):
        return {"plan_type": PlanType.PRO.value, "used": used, "limit": None, "remaining": None}
    limit = FREEMIUM_MONTHLY_ANALYSIS_LIMIT
    return {
        "plan_type": PlanType.FREEMIUM.value,
        "used": used,
        "limit": limit,
        "remaining": max(limit - used, 0),
    }
