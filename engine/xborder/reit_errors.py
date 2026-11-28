"""Actionable acquisition failures, distinct from insufficient financial samples."""
import sys

from requests import RequestException
from .cache import DataUnavailable


class ReitError(DataUnavailable):
    def __init__(self, code, message, **details):
        self.code, self.message, self.details = code, message, details
        super().__init__(f"{code}: {message}")

    def to_dict(self):
        return {"ok": False, "status": "error", "code": self.code, "error": self.code,
                "message": self.message, **self.details}


def pdf_reader():
    try:
        from pypdf import PdfReader
        return PdfReader
    except ModuleNotFoundError as exc:
        hint = ("& " if sys.platform == "win32" else "") + f'"{sys.executable}" -m pip install "pypdf>=6.0,<8"'
        raise ReitError("dependency_missing", f"PDF 解析依赖缺失：{exc.name or 'pypdf'}；请在插件使用的解释器安装：{hint}",
                        dependency=exc.name or "pypdf", interpreter=sys.executable,
                        installation_hint=hint) from exc


def acquisition_error(exc, url):
    if isinstance(exc, ReitError):
        return exc
    source = isinstance(exc, (DataUnavailable, RequestException))
    return ReitError("source_unavailable" if source else "parse_failed",
                     f"{'来源读取失败' if source else '报告解析失败'}：{url}；{type(exc).__name__}: {exc}",
                     url=url, http_status=getattr(getattr(exc, "response", None), "status_code", None))
