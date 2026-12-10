"""住宿业务独立权限；不依赖学生档案维护权限。"""
from app.framework.catalog import PermissionDef

VIEW = 'dormitory:list'
ROOM = 'dormitory:room:manage'
CHECKIN = 'dormitory:checkin'
TRANSFER = 'dormitory:transfer'
CHECKOUT = 'dormitory:checkout'
STAY = 'dormitory:stay:manage'
CHECK = 'dormitory:check:manage'

PERMISSIONS = [
    PermissionDef(VIEW, '查看住宿信息', 'student_affairs'),
    PermissionDef(ROOM, '管理宿舍与床位', 'student_affairs'),
    PermissionDef(CHECKIN, '办理学生入住', 'student_affairs'),
    PermissionDef(TRANSFER, '办理学生调宿', 'student_affairs'),
    PermissionDef(CHECKOUT, '办理学生退宿', 'student_affairs'),
    PermissionDef(STAY, '管理周末留宿', 'student_affairs'),
    PermissionDef(CHECK, '登记和修改查寝', 'student_affairs'),
    PermissionDef('dormitory:duty:view', '查看查寝排班', 'student_affairs'),
    PermissionDef('dormitory:duty:manage', '安排查寝值班老师', 'student_affairs'),
]

WRITE_ACTIONS = {
    'room_create': ROOM,
    'room_update': ROOM,
    'room_delete': ROOM,
    'check_in': CHECKIN,
    'save_stay': STAY,
    'cancel_stay': STAY,
    'save_check': CHECK,
}
