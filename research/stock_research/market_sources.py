"""大盘简报的官方来源，记录缺项与时点，不使用模型猜测新闻。"""
import csv
from datetime import date, datetime, timedelta, timezone
from io import StringIO
import json
import math
import re
from urllib.parse import urlparse
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
import httpx

from .external_briefs import _date, _plain, _value

VIX_SOURCE = "https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
CNN_FEAR_GREED = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
ALPACA_SPY_CHAIN = "https://data.alpaca.markets/v1beta1/options/snapshots/SPY"
FEAR_RATINGS = {"extreme fear": "极度恐惧", "fear": "恐惧", "neutral": "中性",
                "greed": "贪婪", "extreme greed": "极度贪婪"}
FOMC = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
BLS_CALENDAR = "https://www.bls.gov/schedule/news_release/bls.ics"
FEEDS = {
    "美联储货币政策": "https://www.federalreserve.gov/feeds/press_monetary.xml",
    "美国 CPI": "https://www.bls.gov/feed/cpi.rss",
    "美国就业报告": "https://www.bls.gov/feed/empsit.rss",
}
NY = ZoneInfo("America/New_York")
BJ = ZoneInfo("Asia/Shanghai")
MONTHS = {name:i for i,name in enumerate(
    "January February March April May June July August September October November December".split(),1)}


def _download(client, url, **kwargs):
    with client.stream("GET",url,**kwargs) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data)>1_500_000:
                raise ValueError("公开来源响应超过大小上限")
        return bytes(data)


def vix_history(client):
    rows = csv.DictReader(StringIO(_download(client,VIX_SOURCE).decode("utf-8-sig")))
    if not {"DATE","CLOSE"}.issubset(rows.fieldnames or []):
        raise ValueError("VIX CSV 缺少必要字段")
    prices = {}
    for row in rows:
        try:
            day = datetime.strptime(row["DATE"],"%m/%d/%Y").date().isoformat()
            value = float(row["CLOSE"])
        except (ValueError,TypeError):
            continue
        if math.isfinite(value) and value>0:
            prices[day] = value
    return prices


def fear_greed(client, *, reference_time, target):
    try:
        payload = json.loads(_download(client, CNN_FEAR_GREED))
        current = payload["fear_and_greed"]
        score = float(current["score"])
        rating = current["rating"].strip().lower().replace("_", " ")
        updated = datetime.fromisoformat(current["timestamp"])
        if not 0 <= score <= 100 or rating not in FEAR_RATINGS or updated.tzinfo is None:
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return {"status": "unavailable", "message": "CNN 未提供有效的情绪分数或更新时间"}
    except httpx.HTTPError:
        return {"status": "unavailable", "message": "CNN 情绪数据源暂不可用"}
    if updated > reference_time:
        return {"status": "unavailable", "message": "CNN 当前读数晚于简报时点"}
    return {"status": "ready" if updated.astimezone(NY).date().isoformat() >= target else "stale",
            "score": score, "rating": FEAR_RATINGS[rating], "updated_at": updated.isoformat(),
            "updated_beijing": updated.astimezone(BJ).strftime("%m-%d %H:%M"), "source_url": CNN_FEAR_GREED}


def _option_leg(item, *, close_time, reference_time):
    try:
        quote = item["latestQuote"]
        bid, ask = float(quote["bp"]), float(quote["ap"])
        iv = float(item["impliedVolatility"])
        at = datetime.fromisoformat(quote["t"])
        mid = (bid + ask) / 2
        if not (math.isfinite(mid) and 0 < bid <= ask and 0 < iv <= 5 and (ask - bid) <= mid * 0.25):
            return None
        if at.tzinfo is None or at > reference_time or abs(at - close_time) > timedelta(minutes=15):
            return None
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return None
    return {"bid": bid, "ask": ask, "iv": iv, "at": at}


def spy_option_move(client, *, spot, close_time, next_close, reference_time, feed, key, secret):
    """取指定次日到期合约的同执行价报价，计算到次日常规收盘的一倍标准差近似。"""
    expiry = next_close.astimezone(NY).date()
    result = {"status": "unavailable", "target_session": expiry.isoformat(), "feed": feed}
    if not key or not secret:
        return {**result, "message": "未配置 Alpaca 行情凭据"}
    params = {"feed": feed, "limit": 1000, "root_symbol": "SPY", "expiration_date": expiry.isoformat(),
              "strike_price_gte": spot * 0.98, "strike_price_lte": spot * 1.02}
    headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}
    try:
        payload = json.loads(_download(client, ALPACA_SPY_CHAIN, params=params, headers=headers))
        if payload.get("next_page_token"):
            return {**result, "message": "Alpaca 近价期权链返回不完整"}
        snapshots = payload["snapshots"]
    except httpx.HTTPStatusError as exc:
        return {**result, "message": f"Alpaca 期权链 HTTP {exc.response.status_code}"}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return {**result, "message": "Alpaca 期权数据暂不可用或返回格式异常"}
    if not isinstance(snapshots, dict):
        return {**result, "message": "Alpaca 期权链格式异常"}

    pairs = {}
    pattern = re.compile(rf"SPY{expiry:%y%m%d}([CP])(\d{{8}})")
    for symbol, item in snapshots.items():
        match = pattern.fullmatch(symbol)
        if match and (quote := _option_leg(item, close_time=close_time, reference_time=reference_time)):
            strike = int(match[2]) / 1000
            pairs.setdefault(strike, {})[match[1]] = {**quote, "symbol": symbol}
    for strike in sorted(pairs, key=lambda strike: (abs(strike - spot), strike)):
        pair = pairs[strike]
        if not (0.98 * spot <= strike <= 1.02 * spot and "C" in pair and "P" in pair):
            continue
        call, put = pair["C"], pair["P"]
        if abs(call["at"] - put["at"]) > timedelta(minutes=5):
            continue
        anchor = max(call["at"], put["at"])
        years = (next_close - anchor).total_seconds() / (365 * 86400)
        if years <= 0:
            continue
        iv = (call["iv"] + put["iv"]) / 2
        move = iv * math.sqrt(years)
        return {**result, "status": "ready", "as_of": anchor.isoformat(), "strike": strike,
                "call": {**call, "at": call["at"].isoformat()}, "put": {**put, "at": put["at"].isoformat()},
                "iv": iv, "time_years": years, "base_close": spot, "move_pct": move * 100,
                "low": max(0, spot * (1 - move)), "high": spot * (1 + move), "method": "atm_iv_sqrt_act365"}
    return {**result, "message": "缺少同执行价、时间和价差有效的 SPY 次日到期双边报价"}


def _rss(raw, url, name, since, now):
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("RSS 含不支持的实体声明")
    root = ET.fromstring(raw)
    if root.tag.rsplit("}",1)[-1].lower() not in ("rss","feed","rdf"):
        raise ValueError("未返回有效订阅源")
    rows = []
    host = urlparse(url).hostname
    for node in root.iter():
        if node.tag.rsplit("}",1)[-1].lower()!="item":
            continue
        published = _date(_value(node,("pubdate","published","date")))
        title = _plain(_value(node,("title",)))
        link = _value(node,("link",))
        address = urlparse(link)
        if not published or not since<=published<=now or not title or address.hostname!=host or address.scheme!="https":
            continue
        rows.append({"title":title[:180],"url":link,"source":name,"published_at":published.isoformat(),
                     "published_beijing":published.astimezone(BJ).isoformat(),
                     "summary":_plain(_value(node,("description","summary")))[:450]})
    return rows


def _bls(raw, now, through):
    text = re.sub(r"\r?\n[ \t]","",raw.decode("utf-8-sig"))
    if "BEGIN:VCALENDAR" not in text:
        raise ValueError("BLS 未返回有效日历")
    result = []
    recognized = 0
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT",text,re.S):
        title = re.search(r"(?m)^SUMMARY(?:;[^:\r\n]+)?:([^\r\n]+)",block)
        when = re.search(r"(?m)^DTSTART([^:\r\n]*):(\d{8}T\d{6}Z?)\s*$",block)
        if not title or not when:
            continue
        name = ("美国 CPI" if re.search(r"Consumer Price Index",title[1],re.I) else
                "美国就业报告（非农）" if re.search(r"Employment Situation",title[1],re.I) else None)
        if not name:
            continue
        if when[2].endswith("Z"):
            published = datetime.strptime(when[2],"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        else:
            if when[1] and when[1].strip(';') not in ("TZID=America/New_York","TZID=US/Eastern","TZID=US-Eastern",
                                                      "TZID=Eastern Standard Time","TZID=EST5EDT"):
                continue
            published = datetime.strptime(when[2],"%Y%m%dT%H%M%S").replace(tzinfo=NY)
        recognized += 1
        if now<published and published.astimezone(NY).date()<=through:
            result.append({"title":name,"source":"美国劳工统计局","url":BLS_CALENDAR,
                           "date_et":published.astimezone(NY).date().isoformat(),
                           "beijing_time":published.astimezone(BJ).isoformat()})
    if not recognized:
        raise ValueError("BLS 日历未识别到 CPI 或就业报告的发布时间")
    return result


def _fed(raw, now, through):
    soup = BeautifulSoup(raw,"html.parser")
    dates = soup.select(".fomc-meeting__date")
    if not dates:
        raise ValueError("美联储会议日历结构未识别")
    result = []
    recognized = 0
    for node in dates:
        month = node.find_previous(class_="fomc-meeting__month")
        if month is None:
            continue
        year = node.find_previous(string=re.compile(r"^\s*\d{4}\s+FOMC Meetings\s*$"))
        numbers = re.findall(r"\d+",node.get_text(strip=True))
        month_num = MONTHS.get(month.get_text(strip=True).split("/")[-1].strip())
        if not year or not numbers or not month_num:
            continue
        try:
            meeting = date(int(year.strip()[:4]),month_num,int(numbers[-1]))
        except ValueError:
            continue
        recognized += 1
        if now.astimezone(NY).date()<=meeting<=through:
            result.append({"title":"FOMC 会议末日","source":"美联储","url":FOMC,
                           "date_et":meeting.isoformat(),"beijing_time":None})
    if not recognized:
        raise ValueError("美联储会议日历未识别到有效会议日期")
    return result


def macro(client, since, now, through):
    news, events, warnings = [], [], []
    for name,url in FEEDS.items():
        try:
            news.extend(_rss(_download(client,url),url,name,since,now))
        except (httpx.HTTPError,ValueError,ET.ParseError):
            warnings.append(f"{name}订阅源暂不可用")
    for name,url,parse in (("BLS 发布日历",BLS_CALENDAR,_bls),("FOMC 会议日历",FOMC,_fed)):
        try:
            events.extend(parse(_download(client,url),now,through))
        except (httpx.HTTPError,ValueError):
            warnings.append(f"{name}暂不可用")
    news = sorted({n["url"]:n for n in news}.values(),key=lambda n:n["published_at"],reverse=True)[:5]
    events.sort(key=lambda e:(e["date_et"],e["title"]))
    return {"news":[{"id":f"N{i}",**n} for i,n in enumerate(news,1)],
            "events":[{"id":f"E{i}",**e} for i,e in enumerate(events[:5],1)],"warnings":warnings}
