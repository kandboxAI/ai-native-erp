"""学费（L3 教育向）的权限。

后台页面为前端静态路由（``web/src/router/modules/finance.ts`` 下的 ``/education/fees``、``/education/fee-structure``、
``/education/payment-record`` 等），按 ``meta.permissions`` 控制可见，这里不再声明菜单。

与 L2 的分工：
- 读（学费单、欠费名单、收费进度）→ ``education:fee:view`` + 数据范围（``related``/``self``）；
  全校汇总另需 ``ar_report:view``（双闸门，避免任课教师看到收费总额，需求 88）。
- 维护收费计划、执行学期出账 → ``education:fee:plan``。
- **登记缴费记录仍走 L2 的 ``ar_payment:manage``**（需求 87：仅财务有权登记），本文件不重复定义写权限。
- **导出收费报表走 ``ar_report:export``**，不在此另建 ``education:fee:export``——避免经内置角色的「教育模块只读」
  自动落到任课教师身上。
"""

from app.framework.catalog import PermissionDef

PERMISSIONS: list[PermissionDef] = [
    PermissionDef("education:fee:view", "查看学费单与欠费", "education"),
    PermissionDef("education:fee:class-status", "查看本人管理班级缴费状态（无金额）", "education"),
    PermissionDef("education:fee:plan", "维护收费计划与学期出账", "education"),
    PermissionDef("education:collection:view", "查看班主任收款预录名单", "education"),
    PermissionDef("education:collection:manage", "登记与提交本人班级收款名单", "education"),
    PermissionDef("education:collection:review", "财务核对退回与确认班主任交款", "education"),
]

MENUS: list = []
MINIAPP_MENUS: list = []
