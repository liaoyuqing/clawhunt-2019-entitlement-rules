"""S2-CRM 会员等级字典：默认内置桩，设 CRM_DICT_BASE_URL 后走真实 HTTP 接口。"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

DICT_PATH = "/internal/dict/membership-levels"


@dataclass(frozen=True)
class MembershipLevel:
    code: str
    name: str
    order: int


EMBEDDED_LEVELS: tuple[MembershipLevel, ...] = (
    MembershipLevel("basic", "基础会员", 10),
    MembershipLevel("standard", "标准会员", 20),
    MembershipLevel("premium", "优选会员", 30),
    MembershipLevel("vip", "尊享会员", 40),
    MembershipLevel("strategic", "战略会员", 50),
)


class DictionaryUnavailable(RuntimeError):
    """字典接口不可用：调用方转 503，不静默放过非法等级。"""


class EmbeddedDictionary:
    """S2-CRM 未上线时的进程内桩，等级与真实接口同构。"""

    def fetch_levels(self) -> list[MembershipLevel]:
        return list(EMBEDDED_LEVELS)


class HttpDictionary:
    """真实接口：GET {base_url}/internal/dict/membership-levels → {"levels": [...]}。"""

    def __init__(self, base_url: str, timeout: float = 2.0, transport: httpx.BaseTransport | None = None):
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport

    def fetch_levels(self) -> list[MembershipLevel]:
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                response = client.get(f"{self._base_url}{DICT_PATH}")
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise DictionaryUnavailable(f"CRM 字典接口调用失败: {exc}") from exc
        levels = [
            MembershipLevel(str(item["code"]), str(item.get("name") or item["code"]), int(item.get("order", 0)))
            for item in payload.get("levels", [])
        ]
        if not levels:
            raise DictionaryUnavailable("CRM 字典接口返回空等级列表")
        return levels


def build_dictionary(settings) -> EmbeddedDictionary | HttpDictionary:
    if settings.crm_dict_base_url:
        return HttpDictionary(settings.crm_dict_base_url, settings.crm_dict_timeout)
    return EmbeddedDictionary()

