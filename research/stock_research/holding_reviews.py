"""持仓列表与每日复盘共用的估值依据和展示状态。"""
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from .store import Job


def fundamentals(valuation, price, currency):
    if valuation is None:
        return {"state": "not_applicable", "text": "ETF 或基金不适用公司 EPS 估值"}
    if valuation.get("stale"):
        return {"state": "unknown", "text": "估值资料已过期，等待更新"}
    if not valuation.get("scenarios"):
        return {"state": "unknown", "text": valuation.get("message") or "前瞻估值资料待补"}
    if valuation.get("currency") != currency:
        return {"state": "unknown", "text": "估值与行情币种需要核对"}
    try:
        scenarios = {row["name"]: Decimal(str(row["price"])) for row in valuation["scenarios"]}
        low, base, high = (scenarios[name] for name in ("保守", "基准", "乐观"))
        if not all(value.is_finite() for value in (low, base, high)) or not 0 < low <= base <= high:
            raise ValueError
    except (InvalidOperation, KeyError, TypeError, ValueError):
        return {"state": "unknown", "text": "三档估值资料需要核对"}
    price_note = "缺少可比收盘价"
    state = "unknown"
    if price is not None and price.is_finite() and price > 0:
        if price < low:
            state, price_note = "below", "收盘低于区间"
        elif price > high:
            state, price_note = "above", "收盘高于区间"
        else:
            state, price_note = "inside", "收盘位于区间内"
    return {"state": state, "valuation_id": valuation.get("id"),
            "text": f"前瞻估值参考 {low:.2f}–{high:.2f} {currency}（基准 {base:.2f}），{price_note}"}


def _mark(row):
    action = row.get("action")
    technical = row.get("technical") or {}
    fundamental = (row.get("fundamental") or {}).get("state")
    trend = technical.get("trend")
    if action in ("stop", "reduce"):
        return "risk", {"stop": "止损复核", "reduce": "减仓复核"}[action]
    if action == "profit":
        return ("risk" if trend == "偏弱" else "watch"), "止盈复核"
    if trend == "偏弱":
        return "risk", "走势偏弱"
    if action == "unknown" or not trend:
        return "pending", "资料待补"
    if fundamental == "above":
        return "watch", "估值压力"
    if trend == "偏强" and fundamental in ("below", "inside"):
        return "positive", "可考虑加仓" if action == "add" else "走势偏强"
    return "watch", "继续观察"


def _technical_text(row, region):
    view = row.get("technical")
    if not view:
        return "技术资料待补"
    lines = [f"走势{view['trend']}"]
    for key, label in (("support", "支撑"), ("resistance", "压力")):
        zone = view.get(key)
        if zone:
            precision = 3 if region == "CN" else 2
            prices = f"{float(zone['low']):.{precision}f}–{float(zone['high']):.{precision}f}"
            lines.append(f"{label} {prices}" + ("" if zone.get("confirmed") else "（待确认）"))
    return " · ".join(lines)


def attach(session, holdings, region):
    """只读最近一次归档，向页面提供匹配当前持仓的精简复盘。"""
    if not holdings["items"]:
        return
    kind, key = (("scheduled_holdings_brief", "report") if region == "US"
                 else ("scheduled_cn_morning", "holdings_report"))
    archived = Job.result[key]
    report = session.scalar(select(archived).where(Job.kind == kind, Job.status.in_(("completed", "failed")),
        archived["as_of_session"].as_string().is_not(None)).order_by(Job.created_at.desc(), Job.id.desc()).limit(1))
    if not report:
        return
    by_symbol = {row["symbol"]: row for row in report.get("items", [])}
    for position in holdings["items"]:
        row = by_symbol.get(position["symbol"])
        if row is None:
            continue
        source = row.get("source_market_id") if region == "US" else row.get("market_id")
        quote = position["quote"]
        as_of = report.get("as_of_session")
        current = (row.get("position_version", row.get("version")) == position["version"]
                   and row.get("position_id", position["id"]) == position["id"]
                   and as_of and as_of == quote.get("expected_session")
                   and quote.get("state") == "fresh"
                   and source == quote.get("snapshot_id"))
        tone, label = _mark(row) if current else ("pending", "待更新复盘")
        position["review"] = {"tone": tone, "label": label, "is_current": bool(current),
                              "as_of_session": as_of, "technical": _technical_text(row, region),
                              "reason": row.get("reason"),
                              "fundamental": (row.get("fundamental") or {}).get("text") or "该次复盘未记录估值"}
