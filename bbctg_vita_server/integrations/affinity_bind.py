"""ONE 亲和力分包统计。密钥与蛋白基因名接口相同，放请求头 X-API-Key。不跟随重定向。"""

from __future__ import annotations

import logging
import random
import time
from typing import Any

import requests

from core.config import get_settings

logger = logging.getLogger(__name__)

SUCCESS_CODE = 20000
MOUSE_TYPES = ("RM", "RL", "RN")
COUNT_FIELDS = (
    "human_binding_clone_count",
    "human_monkey_binding_clone_count",
    "human_existing_package_count",
    "human_monkey_existing_package_count",
)
RETRY_WAITS = (10, 30, 90)
LIST_TIMEOUT = (5, 60)
ITEM_TIMEOUT = (5, 360)


class AffinityBindError(Exception):
    """清单或单项统计不能使用。消息里不放密钥。"""

    def __init__(self, message: str, *, stop_batch: bool = False) -> None:
        super().__init__(message)
        self.stop_batch = stop_batch


def configured() -> bool:
    settings = get_settings()
    return bool(
        str(settings.one_affinity_bind_base_url or "").strip()
        and str(settings.protein_gene_api_key or "").strip()
    )


def _base_url() -> str:
    return str(get_settings().one_affinity_bind_base_url or "").strip().rstrip("/")


def _key() -> str:
    return str(get_settings().protein_gene_api_key or "").strip()


def _pair_key(snum: str, mouse: str) -> tuple[str, str]:
    return snum.strip().upper(), mouse.strip().upper()


def _request(method: str, path: str, *, json_body: dict | None, timeout: tuple[int, int]) -> dict[str, Any]:
    if not configured():
        raise AffinityBindError("没有配置亲和力分包接口", stop_batch=True)
    url = f"{_base_url()}/{path.lstrip('/')}"
    try:
        response = requests.request(
            method,
            url,
            json=json_body,
            headers={"X-API-Key": _key()},
            timeout=timeout,
            allow_redirects=False,
        )
    except requests.Timeout as exc:
        raise AffinityBindError("亲和力分包接口超时") from exc
    except requests.RequestException as exc:
        raise AffinityBindError("亲和力分包接口连不上") from exc
    if 300 <= response.status_code < 400:
        raise AffinityBindError(f"亲和力分包接口返回 HTTP {response.status_code}，已停止跟随跳转", stop_batch=True)
    if response.status_code == 401:
        raise AffinityBindError("亲和力分包接口密钥无效", stop_batch=True)
    if response.status_code == 400:
        raise AffinityBindError("亲和力分包接口拒绝了请求参数")
    if response.status_code in (403, 404, 405):
        raise AffinityBindError(f"亲和力分包接口返回 HTTP {response.status_code}", stop_batch=True)
    if response.status_code == 503:
        raise AffinityBindError("亲和力分包接口暂不可用", stop_batch=True)
    if response.status_code in (429, 500, 502, 504) or response.status_code >= 500:
        raise AffinityBindError(f"亲和力分包接口返回 HTTP {response.status_code}")
    try:
        body = response.json()
    except ValueError as exc:
        raise AffinityBindError("亲和力分包接口返回的不是 JSON") from exc
    if not isinstance(body, dict) or body.get("code") != SUCCESS_CODE:
        raise AffinityBindError("亲和力分包接口业务码异常")
    return body


def _with_retry(action):
    last: AffinityBindError | None = None
    for attempt, wait in enumerate((0, *RETRY_WAITS)):
        if wait:
            time.sleep(wait + random.uniform(0, 1))
        try:
            return action()
        except AffinityBindError as exc:
            last = exc
            if exc.stop_batch or "拒绝了请求参数" in str(exc):
                raise
            if attempt == len(RETRY_WAITS):
                raise
            logger.warning("亲和力分包接口将重试：%s", exc)
    raise last or AffinityBindError("亲和力分包接口失败")


def available_targets() -> list[tuple[str, str]]:
    """返回去重后的 (靶点编码, 鼠型)。清单异常时整批不能用。"""

    def load():
        body = _request("GET", "available-targets", json_body=None, timeout=LIST_TIMEOUT)
        data = body.get("data")
        total = body.get("total")
        if not isinstance(data, list) or not isinstance(total, int) or total < 0 or total != len(data):
            raise AffinityBindError("候选清单数量和内容对不上", stop_batch=True)
        pairs: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for item in data:
            if not isinstance(item, dict):
                raise AffinityBindError("候选清单字段缺失", stop_batch=True)
            snum = str(item.get("target_snum") or "").strip().upper()
            mouse = str(item.get("mouseid") or "").strip().upper()
            if not snum or len(snum) > 100 or mouse not in MOUSE_TYPES:
                raise AffinityBindError("候选清单里有无法使用的靶点或鼠型", stop_batch=True)
            key = (snum, mouse)
            if key in seen:
                raise AffinityBindError("候选清单里有重复组合", stop_batch=True)
            seen.add(key)
            pairs.append(key)
        return pairs

    return _with_retry(load)


def validate_counts(data: Any) -> dict[str, int]:
    if not isinstance(data, dict):
        raise AffinityBindError("单项统计不是对象")
    counts: dict[str, int] = {}
    for field in COUNT_FIELDS:
        value = data.get(field)
        if type(value) is not int or value < 0:
            raise AffinityBindError("单项统计字段缺失或不是非负整数")
        counts[field] = value
    human, dual, human_pkg, dual_pkg = (counts[field] for field in COUNT_FIELDS)
    if dual > human or human_pkg > human or dual_pkg > dual:
        raise AffinityBindError("单项统计的克隆数和包数对不上")
    if human == 0 and human_pkg != 0 or dual == 0 and dual_pkg != 0:
        raise AffinityBindError("没有克隆时包数必须为零")
    if human > 0 and human_pkg < 1 or dual > 0 and dual_pkg < 1:
        raise AffinityBindError("有克隆时至少要有一个包")
    return counts


def package_statistics(snum: str, mouse: str) -> dict[str, int]:
    target_snum, mouseid = _pair_key(snum, mouse)
    if mouseid not in MOUSE_TYPES or not target_snum:
        raise AffinityBindError("靶点编号或鼠型不能统计")

    def load():
        body = _request(
            "POST",
            "package-statistics",
            json_body={"target_snum": target_snum, "mouseid": mouseid},
            timeout=ITEM_TIMEOUT,
        )
        return validate_counts(body.get("data"))

    return _with_retry(load)
