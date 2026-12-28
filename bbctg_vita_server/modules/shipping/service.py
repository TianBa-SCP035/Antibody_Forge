"""接口 7。按公司、订单和运单号保存包裹，工单只取首次上清发货日。"""
from datetime import date
import re

import requests
from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from core.config import get_settings
from models.discovery import DiscoverySynthesisOrder as Order
from models.shipping import ShippingRecord as Record
from modules.auth.external import CALLBACK_TOKEN_HEADER
from modules.discovery.synthesis_progress import service as synthesis
from modules.discovery.synthesis_progress.constants import (
    STATUS_CANCELLED, STATUS_COMPLETED, SUPPLY_MODE_ARRIVAL, TRANSFECTION_ORDER_PREFIX,
)
from modules.discovery.synthesis_progress.one_sync import sync_derived_statuses
from modules.supernatant_receive.query import _corp_map
from utils.clock import now_local
from utils.workbench_queue import lock_queue


class InvalidShipment(ValueError):
    pass


def _text(item, key, limit):
    value = item.get(key) if isinstance(item, dict) else None
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise InvalidShipment(f"{key} 必须是 1 至 {limit} 字符的非空字符串")
    return value.strip()


def parse(body, expected=None):
    corp = _text(body, "corpName", 64)
    # 供应商在既有上清推送中使用的名称与 Vita 工单简称不同。
    corp = {"gentlegen": "君跻", "擎科生物": "擎科"}.get(corp.casefold(), corp)
    items = body.get("data")
    if not isinstance(items, list) or not 1 <= len(items) <= 1000:
        raise InvalidShipment("data 须为 1 至 1000 条记录")
    packages = {}
    for i, item in enumerate(items, 1):
        number = _text(item, "orderNo", 64).upper()
        tracking = _text(item, "trackingNumber", 128).upper()
        if expected and number != expected:
            raise InvalidShipment("查询返回了其他订单的数据")
        sent = _text(item, "sendOutDate", 10)
        try:
            if date.fromisoformat(sent).isoformat() != sent:
                raise ValueError
        except ValueError:
            raise InvalidShipment(f"第 {i} 条 sendOutDate 须为 yyyy-MM-dd") from None
        goods = {x.strip() for x in re.split("[、,，]", _text(item, "goods", 64))}
        if not goods <= {"上清", "质粒", "甘油菌"}:
            raise InvalidShipment(f"第 {i} 条 goods 不合法")
        key = (corp, number, tracking)
        if key in packages:
            prev, old_goods = packages[key]
            if prev != sent:
                raise InvalidShipment(f"第 {i} 条与同一包裹的发货日期冲突")
            goods |= old_goods
        packages[key] = sent, goods
    return packages


def identity(row):
    return (row.synthetic_corp or "").strip(), (row.order_no or "").strip().upper()


def _records(db, pairs):
    return db.scalars(select(Record).where(
        tuple_(Record.corp_name, Record.order_no).in_(pairs)
    ).order_by(Record.send_out_date, Record.id).with_for_update()).all()


def _apply(row, records):
    if row.status == STATUS_CANCELLED:
        return False
    row.tracking_number = "、".join(r.tracking_number for r in records) or None
    actual = next((r.send_out_date for r in records if "上清" in r.goods), None)
    previous = row.shipping_date
    row.shipping_date = actual
    if not actual and not previous:
        return False
    if row.arrival_date == actual:
        return False
    row.arrival_date = actual
    before = row.status
    if before != STATUS_COMPLETED:
        sync_derived_statuses(row, changed_fields={"arrival_date"})
    return before != row.status


def reconcile(db: Session, pairs, packages=None, source="push"):
    if not pairs:
        return
    lock_queue(db, Order)
    rows = db.scalars(select(Order).where(
        Order.supply_mode == SUPPLY_MODE_ARRIVAL,
        tuple_(Order.synthetic_corp, func.upper(func.trim(Order.order_no))).in_(pairs)
    ).order_by(Order.id).with_for_update().execution_options(populate_existing=True)).all()
    records = _records(db, pairs)
    existing = {(r.corp_name, r.order_no, r.tracking_number): r for r in records}
    now = now_local()
    for key, (sent, goods) in (packages or {}).items():
        rec = existing.get(key)
        if rec is None:
            rec = Record(corp_name=key[0], order_no=key[1], tracking_number=key[2], received_at=now)
            db.add(rec)
        rec.send_out_date = sent
        rec.goods = "、".join(sorted(goods))
        rec.source = source
        rec.updated_at = now
    db.flush()
    grouped = {}
    for rec in _records(db, pairs):
        grouped.setdefault((rec.corp_name, rec.order_no), []).append(rec)
    changed = False
    for row in rows:
        if identity(row) in grouped:
            changed |= _apply(row, grouped[identity(row)])
    if changed:
        synthesis.settle_queue_after_sync(db, queue_locked=True)


def receive(db, body, expected=None):
    packages = parse(body, expected)
    reconcile(db, {k[:2] for k in packages}, packages, "query" if expected else "push")
    db.commit()


def details(db, row):
    corp, number = identity(row)
    if not corp or not number or row.supply_mode != SUPPLY_MODE_ARRIVAL:
        return []
    return [dict(tracking_number=r.tracking_number, goods=r.goods, send_out_date=r.send_out_date)
            for r in db.scalars(select(Record).where(
                Record.corp_name == corp, Record.order_no == number
            ).order_by(Record.send_out_date, Record.id))]


def urls():
    return _corp_map(get_settings().shipping_query_urls)


def pull(db, corp, number):
    url = urls().get(corp)
    if not url or not number or number.startswith(TRANSFECTION_ORDER_PREFIX):
        return "未配置该公司的发货查询接口"
    token = _corp_map(get_settings().shipping_query_tokens).get(corp)
    try:
        response = requests.post(url, json={"orderNo": number},
                                 headers={CALLBACK_TOKEN_HEADER: token} if token else {},
                                 timeout=(3, 10), allow_redirects=False)
        if response.status_code != 200:
            return "发货查询失败"
        reply = response.json()
        if not isinstance(reply, dict) or reply.get("code") != 1 or not isinstance(reply.get("data"), list):
            return "发货查询返回异常"
        if not reply["data"]:
            return "暂无发货记录"
        receive(db, {"corpName": corp, "data": reply["data"]}, number)
        return "已更新发货信息"
    except InvalidShipment as exc:
        return str(exc)
    except (requests.RequestException, ValueError):
        return "发货查询失败"


def pending(db):
    # 推送可能早于工单同步。即使对方还没有提供查询地址，也要补关联。
    match = (Record.corp_name == Order.synthetic_corp) & (Record.order_no == func.upper(func.trim(Order.order_no)))
    pairs = set(db.execute(select(Record.corp_name, Record.order_no).join(Order, match).where(
        Order.supply_mode == SUPPLY_MODE_ARRIVAL, Order.status != STATUS_CANCELLED,
        Order.tracking_number.is_(None)
    ).distinct().limit(200)).tuples().all())
    reconcile(db, pairs)
    db.commit()
    companies = list(urls())
    if not companies:
        return {"matched": len(pairs), "queried": 0}
    targets = db.execute(select(Order.synthetic_corp, func.upper(func.trim(Order.order_no))).where(
        Order.synthetic_corp.in_(companies), Order.supply_mode == SUPPLY_MODE_ARRIVAL,
        Order.status.not_in((STATUS_CANCELLED, STATUS_COMPLETED)), Order.shipping_date.is_(None),
        func.trim(Order.order_no) != "", ~func.upper(Order.order_no).like(f"{TRANSFECTION_ORDER_PREFIX}%"),
    ).order_by(Order.shipping_checked_at, Order.id).limit(40)).all()
    db.commit()
    results = {}
    for corp, number in dict.fromkeys(targets):
        message = pull(db, corp, number)
        results[message] = results.get(message, 0) + 1
        db.query(Order).filter(Order.synthetic_corp == corp, func.upper(func.trim(Order.order_no)) == number,
                               Order.supply_mode == SUPPLY_MODE_ARRIVAL).update(
            {Order.shipping_checked_at: now_local()}, synchronize_session=False)
        db.commit()
    return {"matched": len(pairs), "queried": sum(results.values()), "results": results}
