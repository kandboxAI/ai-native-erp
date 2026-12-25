"""字典导入别名扩展。仅注册的字典启用，显式空列表表示不使用默认别名。"""
from typing import Annotated

from pydantic import Field, StringConstraints

from app.core.exceptions import AppException

ImportAliases = Annotated[list[Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=128,
)]], Field(max_length=50)]

_defaults: dict[str, dict[str, tuple[str, ...]]] = {}


def register_import_aliases(dict_code: str, defaults: dict[str, tuple[str, ...]]) -> None:
    _defaults[dict_code] = defaults


def supports_import_aliases(dict_code: str) -> bool:
    return dict_code in _defaults


def item_aliases(dict_code, item_code, flex_form):
    if not supports_import_aliases(dict_code):
        return None
    values = (flex_form or {}).get("import_aliases")
    if values is None:
        return list(_defaults[dict_code].get(item_code, ()))
    return [s for s in values if isinstance(s, str) and s.strip()] if isinstance(values, list) else []


def validate_aliases(name, aliases, others):
    keys = {name.strip().casefold()}
    result = []
    for value in aliases:
        if any(c in value for c in ",，、;；\r\n"):
            raise AppException("别名不能包含分隔符，请分开填写", 422)
        if value.casefold() not in keys:
            keys.add(value.casefold())
            result.append(value)
    for other_name, other_aliases in others:
        for text in [other_name, *other_aliases]:
            if text.strip().casefold() in keys:
                raise AppException(f"“{text}”已被字典项“{other_name}”使用，请更换名称或别名", 409)
    return result
