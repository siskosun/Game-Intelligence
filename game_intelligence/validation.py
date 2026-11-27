"""Small strict validators shared by the local API and service layer."""
from __future__ import annotations

import json
import math
from typing import Any


class AppError(Exception):
    def __init__(self, message: str, code: str = "invalid_input", status: int = 400, details: Any = None):
        super().__init__(message)
        self.message, self.code, self.status, self.details = message, code, status, details

    def payload(self) -> dict:
        error = {"code": self.code, "message": self.message}
        if self.details is not None:
            error["details"] = self.details
        return {"error": error}


def object_data(value: Any, *, field: str = "data", allowed: set[str] | None = None) -> dict:
    if not isinstance(value, dict):
        raise AppError(f"{field} 必须是 JSON 对象")
    if allowed is not None:
        extra = set(value) - allowed
        if extra:
            raise AppError(f"不支持字段：{', '.join(sorted(extra))}")
    finite_json(value)
    return value


def text(value: Any, field: str, *, required: bool = False, maximum: int = 20000) -> str:
    if not isinstance(value, str):
        raise AppError(f"{field} 必须是字符串")
    if required and not value.strip():
        raise AppError(f"{field} 不能为空")
    if len(value) > maximum:
        raise AppError(f"{field} 超出 {maximum} 字符限制")
    if "\x00" in value:
        raise AppError(f"{field} 不能包含空字节")
    return value.strip() if required else value


def choice(value: Any, field: str, options: set[str]) -> str:
    if not isinstance(value, str) or value not in options:
        raise AppError(f"{field} 必须是：{', '.join(sorted(options))}")
    return value


def string_list(value: Any, field: str, *, maximum: int = 1000) -> list[str]:
    if not isinstance(value, list) or len(value) > maximum:
        raise AppError(f"{field} 必须是最多 {maximum} 项的数组")
    result = [text(item, field, required=True, maximum=20000) for item in value]
    if len(result) != len(set(result)):
        raise AppError(f"{field} 不可重复")
    return result


def finite_json(value: Any, depth: int = 0) -> None:
    if depth > 30:
        raise AppError("JSON 嵌套层数超过限制")
    if isinstance(value, float) and not math.isfinite(value):
        raise AppError("JSON 数值必须有限")
    if isinstance(value, dict):
        if len(value) > 10000:
            raise AppError("JSON 对象过大")
        for key, item in value.items():
            if not isinstance(key, str):
                raise AppError("JSON 键必须为字符串")
            finite_json(item, depth + 1)
    elif isinstance(value, list):
        if len(value) > 100000:
            raise AppError("JSON 数组过大")
        for item in value:
            finite_json(item, depth + 1)
    elif not (value is None or isinstance(value, (str, int, float, bool))):
        raise AppError("输入包含非 JSON 数据")


def json_object(value: Any, field: str, *, max_bytes: int = 1000000) -> dict:
    result = object_data(value, field=field)
    if len(json.dumps(result, ensure_ascii=False).encode()) > max_bytes:
        raise AppError(f"{field} 太大")
    return result
