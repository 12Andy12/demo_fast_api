import re
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, field_validator
from pydantic_core import PydanticCustomError

# Практический потолок адреса — 254 символа. Пустая строка значит «почты нет».
_EMAIL_RE = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)


def _normalize_email(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise PydanticCustomError("email_invalid", "Некорректный адрес почты")
    email = value.strip().lower()
    if not email:
        return None
    if len(email) > 254 or _EMAIL_RE.fullmatch(email) is None:
        raise PydanticCustomError("email_invalid", "Некорректный адрес почты")
    return email


EmailAddress = Annotated[str | None, BeforeValidator(_normalize_email)]


class UserRequest(BaseModel):
    login: str = Field(..., max_length=127)


class EmailUpdate(BaseModel):
    # null и пустая строка очищают почту. Само поле в теле запроса обязательно.
    email: EmailAddress


class UserCreateForm(BaseModel):
    username: str
    password: str
    email: EmailAddress = None


class UserCreate(BaseModel):
    username: str  # TODO: field_validator
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not re.search(r"[A-Z]", v):
            raise ValueError("Пароль должен содержать хотя бы одну заглавную букву")
        if not re.search(r"[a-z]", v):
            raise ValueError("Пароль должен содержать хотя бы одну строчную букву")
        if not re.search(r"\d", v):
            raise ValueError("Пароль должен содержать хотя бы одну цифру")
        return v
