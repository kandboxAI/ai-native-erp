"""生产人员登录账号查询表达式，所有执行及排程入口共用。"""
from sqlalchemy import case

from app.modules.masterdata.models import MdPerson
from .workforce_models import MesProductionPerson


def worker_user_id():
    return case(
        (MesProductionPerson.has_login_override.is_(True), MesProductionPerson.login_user_id),
        else_=MdPerson.user_id,
    )
