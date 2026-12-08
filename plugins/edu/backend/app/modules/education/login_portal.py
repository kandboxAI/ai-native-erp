from fastapi import status
from app.auth.schemas import AuthenticatedUser, LoginPortal
from app.core.exceptions import AppException

FAMILY_ACCOUNT_USED_FOR_EMPLOYEE_LOGIN_MESSAGE = "该账号为家长账号，请切换到家长端登录或使用教职工账号登录"
EMPLOYEE_ACCOUNT_USED_FOR_FAMILY_LOGIN_MESSAGE = "该账号没有监护人身份，请切换到教职工端登录"

def enforce_login_portal(auth_user: AuthenticatedUser, portal: LoginPortal | None) -> None:
    """门户按身份数据判断：家长端要求本人是监护人；教职工端要求不是“只有监护人身份”的账号。"""
    if portal is None:
        return
    if portal == "family":
        if not auth_user.is_guardian:
            raise AppException(EMPLOYEE_ACCOUNT_USED_FOR_FAMILY_LOGIN_MESSAGE, status_code=status.HTTP_403_FORBIDDEN)
        return
    if auth_user.is_guardian and not auth_user.is_teacher and not auth_user.permissions:
        raise AppException(FAMILY_ACCOUNT_USED_FOR_EMPLOYEE_LOGIN_MESSAGE, status_code=status.HTTP_403_FORBIDDEN)
