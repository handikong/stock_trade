"""由 SPY 完整日线计算大盘推送条件与次日开盘参考。"""
import math
from statistics import quantiles

from . import futu_macd
from .config import settings
from .price_features import wilder_atr

MOMENTUM_LABELS = {
    "GREEN": "动能偏强",
    "WATCH": "动能修复",
    "RED": "动能偏弱",
    "UNKNOWN": "动能待确认",
}


def _positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError("SPY 价格或波动数据无效")
    return number


def band_status(bars, target, calendar):
    result = {
        "symbol": "SPY", "as_of_session": target, "state": "UNKNOWN", "label": MOMENTUM_LABELS["UNKNOWN"],
        "allow_buy_push": False, "message": "SPY 缺少目标交易日的完整连续日线",
    }
    try:
        params = futu_macd.policy()
        cfg = params["policy"]
        warmup = max(60, 3 * max(cfg["long_slow"], cfg["long_signal"], cfg["short_slow"]))
        if len(bars) < warmup or bars[-1]["date"] != target:
            return result
        days = calendar.sessions_in_range(bars[-warmup]["date"], target)
        if [d.date().isoformat() for d in days] != [b["date"] for b in bars[-warmup:]]:
            return result
        # 只用原富途色带，保留相同复权与 EMA 预热口径。
        rows = futu_macd.calculate(bars, {**params, "policy": {**cfg, "trend": None}})
        row = rows[-1]
        fast, slow = 2 / (cfg["long_fast"] + 1), 2 / (cfg["long_slow"] + 1)
        # 下一根 DIF ≥ DEA 等价于下一根 DIF ≥ 今日 DEA。
        carry = (1 - fast) * row["ema_long_fast"] - (1 - slow) * row["ema_long_slow"]
        flip = (row["dea_long"] - carry) / (fast - slow)
        close = _positive(bars[-1]["close"])
        adj_close = _positive(bars[-1]["adjusted_close"])
        atr = _positive(wilder_atr(bars, 14)) * (close / adj_close)
        flip_quote = _positive(flip) * (close / row["price"])
        distance = max(0, flip_quote - close)
        a, b, c = (r["macd"] for r in rows[-3:])
        shrinking = a < b < c < 0
    except (ValueError, KeyError, TypeError, ArithmeticError):
        return {**result, "message": "SPY 动能计算所需参数、交易日历或日线无效"}

    max_atr = settings.market_brief_flip_max_atr
    if row["band_color"] == "GREEN":
        state, message = "GREEN", "SPY 日线动能偏强，正常推送有效买点"
    elif shrinking and distance <= max_atr * atr:
        state, message = "WATCH", "SPY 负动能持续收窄且接近转强价，买点作为观察信号"
    else:
        state, message = "RED", "SPY 日线动能偏弱，尚未满足修复条件"
    return {**result, "state": state, "label": MOMENTUM_LABELS[state], "message": message, "allow_buy_push": state in ("WATCH", "GREEN"),
            "band_color": row["band_color"], "ema_periods": [cfg["long_fast"], cfg["long_slow"], cfg["long_signal"]],
            "last_macd": [a, b, c], "red_shrinking": shrinking, "close": close, "flip_close": flip_quote,
            "required_rise_pct": 100 * distance / close, "atr14": atr, "max_distance_atr": max_atr}


def opening_range(bars, calendar, next_session):
    """用相邻交易日的复权跳空样本估计下一交易日开盘价。"""
    unavailable = {"status": "unavailable", "target_session": next_session, "message": "SPY 有效历史跳空样本不足"}
    window = bars[-253:]
    if len(window) < 121:
        return unavailable
    days = [d.date().isoformat() for d in calendar.sessions_in_range(window[0]["date"], window[-1]["date"])]
    predecessors = dict(zip(days[1:], days))
    gaps = []
    for previous, current in zip(window, window[1:]):
        if predecessors.get(current["date"]) != previous["date"]:
            continue
        try:
            opened = _positive(current["adjusted_open"])
            closed = _positive(previous["adjusted_close"])
            gap = opened / closed - 1
            if math.isfinite(gap):
                gaps.append(gap)
        except (ValueError, KeyError, TypeError, ArithmeticError):
            continue
    if len(gaps) < 120:
        return unavailable
    percentiles = quantiles(gaps, n=100, method="inclusive")
    try:
        close = _positive(bars[-1]["close"])
    except (ValueError, KeyError, TypeError, OverflowError):
        return {**unavailable, "message": "SPY 目标日收盘价无效"}
    return {"status": "ready", "target_session": next_session, "samples": len(gaps), "base_close": close,
            "low": close * (1 + percentiles[15]), "high": close * (1 + percentiles[83]),
            "method": "adjusted_close_to_next_open_p16_p84"}
