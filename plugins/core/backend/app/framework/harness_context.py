"""由服务端内部派发建立的模型调用上下文；不信任客户端自报请求头。"""

from contextlib import contextmanager
from contextvars import ContextVar

_model_request = ContextVar("model_request", default=None)


def is_model_request():
    return _model_request.get() is not None


def record_validation_error(detail):
    if (context := _model_request.get()) is not None:
        context["validation_error"] = detail


@contextmanager
def model_request_context():
    # 内部 ASGI 派发可能复制上下文。每次请求独享结果，不解析上游的任意报错正文。
    context = {}
    token = _model_request.set(context)
    try:
        yield context
    finally:
        _model_request.reset(token)
