import hmac

import bcrypt

from app.core.config import get_settings


def default_account_password() -> str | None:
    value = getattr(get_settings(), "init_admin_password", None)
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


def is_default_account_password(password: str) -> bool:
    expected = default_account_password()
    if not expected or not isinstance(password, str):
        return False
    return hmac.compare_digest(password.encode(), expected.encode())


def stored_password_is_default(password_hash: str | None) -> bool:
    expected = default_account_password()
    if not password_hash or not expected:
        return False
    try:
        return verify_password(expected, password_hash)
    except ValueError:
        return False


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
