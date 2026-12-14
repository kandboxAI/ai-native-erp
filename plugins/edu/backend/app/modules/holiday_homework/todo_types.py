from app.modules.todo.registry import TodoType
from .todo_repository import TYPE
from .todo_service import present, execute, sources, prepare

TODO_TYPES = [TodoType(TYPE, '寒暑假作业待提交', present, execute, sources, prepare=prepare)]
