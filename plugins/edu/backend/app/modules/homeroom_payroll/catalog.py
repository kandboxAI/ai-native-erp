from app.framework.catalog import PermissionDef
PERMISSIONS = [PermissionDef("homeroom_payroll:"+key,label,"student_affairs") for key,label in (
    ("list","查询班主任工资核算"),("detail","查看班主任工资核算详情"),
    ("generate","生成月度班主任工资核算"),("update","修改其他费用和奖扣款"),
    ("rules","维护档次与绩效津贴对应"),("recalculate","同步来源并重新核算工资"),
)]
