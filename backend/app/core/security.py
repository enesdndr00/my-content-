"""Şifre hashleme ve JWT üretimi.

passlib 1.7.4, bcrypt 4.1+ sürümünde 72 bayt sınırını hata olarak fırlatır ve
kendi kendini sınarken çöker. API 72 bayttan uzun şifreyi zaten reddeder;
aşağıdaki sarmalayıcı yalnızca kütüphanenin açılış testini ayakta tutar.
"""

from datetime import timedelta

import bcrypt
from jose import jwt
from passlib.context import CryptContext

from app.core.config import settings
from app.core.database import utcnow

_bcrypt_hashpw = bcrypt.hashpw


def _hashpw_compat(password: bytes, salt: bytes) -> bytes:
    if isinstance(password, str):
        password = password.encode("utf-8")
    return _bcrypt_hashpw(password[:72], salt)


bcrypt.hashpw = _hashpw_compat  # type: ignore[assignment]

if not hasattr(bcrypt, "__about__"):
    bcrypt.__about__ = type("about", (), {"__version__": bcrypt.__version__})  # type: ignore[attr-defined]

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
# Hesabı olmayan giriş denemesinin süresini, gerçek hash kontrolüne yaklaştırır.
DUMMY_PASSWORD_HASH = pwd_context.hash("fiyatradar-zaman-dengeleme")

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except (ValueError, TypeError):
        return False


def create_access_token(subject: str, expires_delta: timedelta | None = None) -> str:
    if not settings.SECRET_KEY:
        raise RuntimeError("SECRET_KEY tanımlı değil")
    expire = utcnow() + (
        expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {"sub": subject, "exp": expire}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)
