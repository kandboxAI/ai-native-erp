"""知识库属于可选 L1 能力，权限模块编码用于统一过滤租户启停。"""
from app.framework.catalog import MenuDef, PermissionDef

PERSONAL_PERMISSION = "knowledge:personal"
PERMISSIONS = [
    PermissionDef(PERSONAL_PERMISSION, "访问我的知识库", "knowledge"),
    PermissionDef("knowledge:connection:manage", "管理知识引擎连接", "knowledge"),
    PermissionDef("knowledge:authorization:manage", "管理知识文档与授权", "knowledge"),
    PermissionDef("knowledge:read", "检索和读取已授权知识", "knowledge"),
    PermissionDef("knowledge:contribute", "贡献知识草稿与提交审核", "knowledge"),
    PermissionDef("knowledge:review", "审核知识文档版本", "knowledge"),
    PermissionDef("knowledge:publish", "发布已审核知识版本", "knowledge"),
]
DICT_ITEMS = {"sys_module": [("knowledge", "企业知识库")]}
RETIRED_MENU_KEYS = ("KnowledgePositions", "KnowledgePersonal")
MENUS = [
    MenuDef("KnowledgeManagement", "知识管理", "directory", path="/knowledge", icon="ri:book-open-line", sort_no=65),
    MenuDef(
        "KnowledgeConnections", "知识库引擎", "menu",
        parent_key="KnowledgeManagement", path="/knowledge/connections", component="knowledge/connections",
        permission_key="knowledge:connection:manage", sort_no=1, previous_names=("引擎连接", "知识库配置"),
    ),
    # 共用入口按真实功能权限默认可见，资料范围仍由知识授权控制。
    MenuDef(
        "KnowledgeAuthorization", "知识库文档", "menu",
        parent_key="KnowledgeManagement", path="/knowledge/authorization", component="knowledge/authorization",
        default_permissions_any=("knowledge:read", "knowledge:contribute", "knowledge:authorization:manage"),
        icon="ri/file-paper-2-line", sort_no=2, previous_names=("共享知识库", "文档与授权", "文档"), previous_icons=(None, ""),
    ),
]
