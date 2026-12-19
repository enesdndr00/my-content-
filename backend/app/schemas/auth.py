import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.user import PlanType
from app.schemas.analysis import QuotaStatus

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(value: str) -> str:
    email = value.strip().lower()
    if len(email) > 255 or not _EMAIL_RE.fullmatch(email):
        raise ValueError("Geçerli bir e-posta adresi girin.")
    return email


def _validate_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Şifre en az 8 karakter olmalıdır.")
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Şifre en fazla 72 bayt olabilir.")
    return value


def _normalize_company(value: str) -> str:
    company = " ".join(value.split())
    if len(company) < 2 or len(company) > 255:
        raise ValueError("Firma adı 2 ile 255 karakter arasında olmalıdır.")
    if "<" in company or ">" in company:
        raise ValueError("Firma adında izin verilmeyen karakterler var.")
    return company


class RegisterRequest(BaseModel):
    email: str
    password: str
    company_name: str = Field(min_length=1, max_length=255)

    @field_validator("email")
    @classmethod
    def email_ok(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("password")
    @classmethod
    def password_ok(cls, value: str) -> str:
        return _validate_password(value)

    @field_validator("company_name")
    @classmethod
    def company_ok(cls, value: str) -> str:
        return _normalize_company(value)


class LoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def email_ok(cls, value: str) -> str:
        return _normalize_email(value)


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    company_name: str
    plan_type: PlanType
    monthly_analysis_count: int


class MeResponse(UserPublic):
    quota: QuotaStatus


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic
