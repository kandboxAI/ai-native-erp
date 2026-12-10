"""知识机密配置接口校验失败时，不回显请求值或上下文。"""

from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute


class SensitiveRequestRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def protected(request):
            try:
                return await handler(request)
            except RequestValidationError as error:
                safe_errors = [{**{key: value for key, value in item.items() if key in {"loc", "msg", "type"}}, "input": "[已隐藏]"}
                               for item in error.errors()]
                raise RequestValidationError(safe_errors) from None

        return protected
