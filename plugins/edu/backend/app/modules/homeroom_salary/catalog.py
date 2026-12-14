from app.framework.catalog import PermissionDef
PERMISSIONS = [PermissionDef("homeroom_salary:" + key, label, "student_affairs") for key, label in (
    ("list", "查询基本工资核算"), ("detail", "查看基本工资核算详情"),
    ("generate", "生成基本工资核算"), ("update", "维护核算人数和备注"),
    ("rules", "维护基本工资计算准则"), ("recalculate", "重新核算基本工资"),
)]
