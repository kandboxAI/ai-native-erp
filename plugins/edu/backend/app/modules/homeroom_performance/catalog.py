from app.framework.catalog import PermissionDef
PERMISSIONS = [PermissionDef("homeroom_performance:"+key,label,"student_affairs") for key,label in (
("list","查询班主任绩效考核"),("detail","查看绩效考核及督察依据"),("generate","生成月度绩效考核"),("update","维护绩效考核备注"),("rules","维护绩效考核准则"))]
