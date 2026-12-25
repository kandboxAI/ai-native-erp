"""按同级顺序构造任务树，编号、工时和进度均按当前结构实时计算。"""
from collections import defaultdict
from hashlib import sha256

from app.core.exceptions import AppException

MAX_DEPTH = 5


def task_progress(row):
    if row.status_code == "done":
        return 100
    if row.status_code in {"todo", "cancelled"}:
        return 0
    return getattr(row, "progress_rate", 0) or 0


def progress_for(status, requested, previous):
    if status == "done":
        return 100
    if status in {"todo", "cancelled"}:
        return 0
    value = requested if requested is not None else (previous if previous < 100 else 0)
    if value == 100:
        raise AppException("进度达到 100% 时请同时选择已完成", status_code=422)
    return value


class TaskOutline:
    def __init__(self, rows):
        self.tasks = {row.id: row for row in rows}
        self.children = defaultdict(list)
        digest = sha256()
        for row in rows:
            self.children[row.parent_task_id].append(row.id)
            digest.update(f"{row.id}:{row.parent_task_id}:{row.sort_order};".encode())
        self.revision = digest.hexdigest()
        self.depth = {}
        self.height = {}
        self.items = self._branch(None, "", 1)
        if len(self.depth) != len(self.tasks):
            raise AppException(message="任务层级存在循环或缺少上级，请检查项目数据", status_code=409)

    def _branch(self, parent, prefix, depth):
        items = []
        for index, identity in enumerate(self.children.get(parent, ()), 1):
            if depth > MAX_DEPTH:
                raise AppException(message="任务层级超过限制", status_code=409)
            row = self.tasks[identity]
            self.depth[identity] = depth
            number = f"{prefix}{index}"
            children = self._branch(identity, number + ".", depth + 1)
            self.height[identity] = 1 + max((self.height[c["id"]] for c in children), default=0)
            total = sum(c["total"] for c in children) if children else 1
            points = sum(c["progress_points"] for c in children) if children else task_progress(row)
            items.append({
                "id": identity, "number": number, "task_name": row.task_name,
                "parent_task_id": parent, "assignee_employee_id": row.assignee_employee_id,
                "status_code": None if children else row.status_code,
                "total": total, "progress_points": points, "progress_rate": round(points / total, 1),
                "done": sum(c["done"] for c in children) if children else int(row.status_code == "done"),
                "estimated_hours": sum(c["estimated_hours"] for c in children) if children else row.estimated_hours,
                "actual_hours": sum(c["actual_hours"] for c in children) if children else row.actual_hours,
                "children": children,
            })
        return items

    def check_parent(self, parent, identity=None):
        if parent is not None and parent not in self.tasks:
            raise AppException(message="上级任务不存在或不在本项目内", status_code=422)
        ancestor = parent
        while ancestor is not None:
            if ancestor == identity:
                raise AppException(message="不能移到自身或下级任务下", status_code=422)
            ancestor = self.tasks[ancestor].parent_task_id
        if self.depth.get(parent, 0) + self.height.get(identity, 1) > MAX_DEPTH:
            raise AppException(message=f"任务分解最多支持 {MAX_DEPTH} 级，请选择更高层级", status_code=422)

    def move_order(self, identity, body):
        if body.revision != self.revision:
            raise AppException(message="任务结构已变更，请刷新后重新移动", status_code=409)
        if identity not in self.tasks:
            raise AppException(message="任务不存在或不在本项目内", status_code=404)
        self.check_parent(body.parent_task_id, identity)
        siblings = [key for key in self.children[body.parent_task_id] if key != identity]
        if body.before_task_id is None:
            siblings.append(identity)
        elif body.before_task_id in siblings:
            siblings.insert(siblings.index(body.before_task_id), identity)
        else:
            raise AppException(message="目标位置不在同一层级", status_code=422)
        return siblings
