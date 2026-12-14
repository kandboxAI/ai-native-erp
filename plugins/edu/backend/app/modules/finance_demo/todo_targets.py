from app.modules.todo.targets import TodoWebTarget
from .reimbursement_repository import PAYMENT_TODO

TODO_WEB_TARGETS = [TodoWebTarget(PAYMENT_TODO, 'FinExpenseClaim', ('finance_reimbursement:list', 'finance_reimbursement:pay'))]
