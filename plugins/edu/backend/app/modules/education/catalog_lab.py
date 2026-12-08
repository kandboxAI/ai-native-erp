"""实训室管理（需求 18 / 批次 P2-3）的权限定义。

实训室本体是 `edu_room`（`room_type_code` 取 `training_room` / `computer_lab`），
`edu_res_lab` 只放实训室专属属性；设备、使用安排、故障各自一张表。

分工：
- `education:lab:view`：查看实训室、设备台账、使用安排、故障与可用数（教务端与后勤端共用）；
- `education:lab:manage`：维护实训室档案与设备实例（登记、改状态、报废）；
- `education:lab:usage`：旧手工使用安排的兼容权限，保留标识；写入已停用，课程统一由排课维护；
- `education:lab:fault`：上报故障、处置故障（受理/维修中/待配件/完成/取消）；
- `education:lab:repair`：后勤侧的维修动作（受理、开始维修、完成、改派处理人）；
- `education:lab:export`：导出实训室台账与故障台账。
"""

from app.framework.catalog import PermissionDef

PERMISSIONS: list[PermissionDef] = [
    PermissionDef("education:lab:view", "查看实训室与设备", "education"),
    PermissionDef("education:lab:manage", "维护实训室档案与设备台账", "education"),
    PermissionDef("education:lab:usage", "维护实训室使用安排", "education"),
    PermissionDef("education:lab:fault", "上报与处置实训室故障", "education"),
    PermissionDef("education:lab:repair", "执行实训室维修动作", "education"),
    PermissionDef("education:lab:export", "导出实训室台账", "education"),
    PermissionDef("education:lab:reserve", "统筹课程场地与设备预占", "education"),
    PermissionDef("education:lab:confirm", "确认本人课程的课前资源", "education"),
]
MENUS: list = []
