from app.framework.catalog import crud_permissions
PERMISSIONS = crud_permissions("homeroom_ledger", "督察记录", "student_affairs", actions=("list", "detail", "create", "update", "delete"))
