"""上游协议层：请求拼装 + 鉴权 + 返回归一化。

**这里不发请求。** 取数已经统一走 `app/search/plugins/`（pansou 插件机制），
本模块只提供"怎么跟这条上游说话"的三件事，插件和探针共用同一份口径：

| 函数 | 作用 |
|---|---|
| `build_request()` | 拼直连 URL（apikey 在 query string）+ JSON body（查询参数） |
| `upstream_headers()` | 请求头（不需要签名，带正常 UA/origin/referer 即可） |
| `normalize_payload()` | 校验 code（1004/1005 分人话）+ 字段归一化 |

鉴权走的是 iDataRiver 文档里的公开直连接口：`POST https://apiok.us{path}?apikey=...`，
实测只带 apikey + 常规请求头就能通，**不需要 x-idr-sign / x-idr-time，也不需要 cookie**。
`x-idr-sign` 那套只是平台控制台代理 `/api/user/app/mapi` 的前端防刷签名。
"""

from __future__ import annotations

import re
from urllib.parse import quote

from .config import get_settings

TAG_RE = re.compile(r"<[^>]+>")

PLATFORM_NAMES = {
    "quark": "夸克网盘", "baidu": "百度网盘", "ali": "阿里云盘", "uc": "UC网盘",
    "xunlei": "迅雷网盘", "115": "115网盘", "123": "123云盘", "tianyi": "天翼云盘",
    "yidong": "移动云盘", "wo": "联通云盘", "guangya": "光鸭云盘", "lanzou": "蓝奏云",
    "weiyun": "腾讯微云", "ctfile": "城通网盘", "pikpak": "PikPak", "magnet": "磁力链接",
}

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"
)

# 直连接口的固定路径，改动需同步上游文档
UPSTREAM_PATH = "/api/b9d1/search"


class UpstreamError(RuntimeError):
    """上游失败。code 保留上游原始返回码，便于上层判断是不是权限/余额问题。"""

    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


def _clean(value) -> str:
    if not isinstance(value, str):
        return ""
    return TAG_RE.sub("", value).strip()


def _to_int(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _normalize(data: dict, page: int, page_size: int) -> dict:
    result = data.get("result") or {}
    items = []
    for raw in result.get("items") or []:
        if not isinstance(raw, dict):
            continue
        platform = _clean(raw.get("platform")).lower()
        items.append({
            "hsid": _clean(raw.get("hsid")),
            "platform": platform,
            "platformName": _clean(raw.get("platformName")) or PLATFORM_NAMES.get(platform, "其他"),
            "title": _clean(raw.get("title")),
            "shareUrl": _clean(raw.get("shareUrl")),
            "shareCode": _clean(raw.get("shareCode")),
            "sharePwd": _clean(raw.get("sharePwd")),
            "fileCount": _to_int(raw.get("fileCount")),
            "sizeBytes": _to_int(raw.get("sizeBytes")),
            "indexedTime": "",
        })

    pg = result.get("pagination") or {}
    return {
        "items": items,
        "pagination": {
            "page": _to_int(pg.get("page"), page),
            "pageSize": _to_int(pg.get("pageSize"), page_size),
            "total": _to_int(pg.get("total")),
            "totalPages": _to_int(pg.get("totalPages")),
        },
        # 耗时由 main.py 自己掐表（tookMs），这里只透传上游计费字段
        "_meta": {"credits": _to_int(data.get("credits"))},
    }


def build_request(
    query: str, platforms: list[str], page: int, page_size: int, scope: str
) -> tuple[str, dict]:
    """拼直连请求：返回 (完整 URL, JSON body)。

    apikey 放 query string（上游文档要求），body 只放检索参数。
    插件层（`app/search/plugins/haisou.py`）与探针共用这一份参数拼装，
    避免"某处少传一个字段就搜出另一批结果"这种漂移。
    """
    settings = get_settings()
    params = {
        "query": query,
        "searchIn": scope if scope in ("title", "all") else "title",
        "page": page,
        "pageSize": page_size,
    }
    # 空数组会被上游判成参数错误，无筛选时整个字段不传
    if platforms:
        params["platforms"] = platforms

    base = (settings.idr_url or "https://apiok.us").rstrip("/")
    url = f"{base}{UPSTREAM_PATH}?apikey={quote(settings.api_key, safe='')}"
    return url, params


def upstream_headers() -> dict:
    """上游请求头。

    直连接口只认 apikey，不需要 x-idr-sign / x-idr-time。带上常规的
    origin/referer 和 User-Agent（插件层会补 UA），避免被 Cloudflare 当脚本拦掉。
    """
    return {
        "accept": "application/json",
        "content-type": "application/json",
        "origin": "https://www.idatariver.com",
        "referer": "https://www.idatariver.com/",
        "x-idr-locale": "zh-cn",
    }


def normalize_payload(data: dict, page: int, page_size: int) -> dict:
    """校验上游返回码 + 归一化。

    错误码在这里统一分出人话，插件层直接复用：1004 权限不足、1005 apikey
    无效/余额不足，两者都不是"重试能好"的错误。
    """
    code = _to_int(data.get("code"), -1)
    if code == 1004:
        raise UpstreamError("上游权限不足（1004），检查 apikey 是否有该接口权限", code=1004)
    if code == 1005:
        raise UpstreamError("上游判定 apikey 无效或余额不足（1005）", code=1005)
    if code != 0:
        msg = _clean(data.get("msg"))
        raise UpstreamError(f"上游失败（{code}）{msg}", code=code)

    return _normalize(data, page, page_size)

