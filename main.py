import json
import os
import time
from datetime import datetime
from flask import Flask, abort, request
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, TextMessage, TextSendMessage
import requests

app = Flask(__name__)

line_bot_api = LineBotApi(os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", ""))
handler = WebhookHandler(os.environ.get("LINE_CHANNEL_SECRET", ""))

CACHE_FILE = "latest_rates.json"
TWSE_LIST_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TWSE_MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
TWSE_STOCK_DAY_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"

MIN_GAIN_PCT = 9.0
MAX_DISPLAY_ITEMS = 20
BATCH_SIZE = 80

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*;q=0.8",
    "Referer": "https://mis.twse.com.tw/stock/fibest.jsp",
}


def _load_saved_cache() -> dict:
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            print(f"[快取讀取失敗] {exc}")
    return {}


def _save_cache(data: dict) -> None:
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[快取寫入失敗] {exc}")


def _to_float(val) -> float | None:
    if val is None:
        return None
    s = str(val).replace(",", "").replace("+", "").strip()
    if not s or s in ("--", "-", "X", "N/A"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _month_first_day_str(dt: datetime, offset_months: int = 0) -> str:
    year = dt.year
    month = dt.month + offset_months
    while month <= 0:
        month += 12
        year -= 1
    while month > 12:
        month -= 12
        year += 1
    return f"{year:04d}{month:02d}01"


def _get_twse_stock_codes() -> list[tuple[str, str]]:
    resp = requests.get(TWSE_LIST_URL, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    rows = resp.json()
    if not isinstance(rows, list):
        raise ValueError("TWSE 股票清單格式非清單")

    codes = []
    for row in rows:
        code = str(row.get("Code", "")).strip()
        name = str(row.get("Name", "")).strip()
        if code and name and code.isalnum():
            codes.append((code, name))
    return codes


def _get_prev_5days_volumes(
    sess: requests.Session, code: str, now_dt: datetime
) -> list[tuple[str, float]]:
    """取得該股票過去 5 個已收盤交易日的 (日期, 成交張數) 清單。"""
    today_str = now_dt.strftime("%Y/%m/%d")
    daily_vols: list[tuple[str, float]] = []

    for month_offset in (0, -1, -2):
        params = {
            "date": _month_first_day_str(now_dt, month_offset),
            "stockNo": code,
            "response": "json",
        }
        try:
            resp = sess.get(TWSE_STOCK_DAY_URL, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if data.get("stat") != "OK":
                continue

            for row in data.get("data") or []:
                if len(row) < 2:
                    continue
                roc_date = str(row[0]).strip()
                parts = roc_date.split("/")
                if len(parts) == 3 and parts[0].isdigit():
                    ad_date = f"{int(parts[0]) + 1911:04d}/{parts[1]}/{parts[2]}"
                    if ad_date >= today_str:
                        continue
                shares = _to_float(row[1])
                if shares is not None and shares > 0:
                    daily_vols.append((roc_date, shares / 1000.0))
        except Exception as exc:
            print(f"[歷史量查詢失敗 {code} offset={month_offset}] {exc}")

        if len(daily_vols) >= 5:
            break
        time.sleep(0.15)

    return daily_vols[-5:]


def _get_prev_5days_max_lots(sess: requests.Session, code: str, now_dt: datetime) -> float | None:
    """取得該股票過去 5 個已收盤交易日的最高成交量（單位：張）。"""
    daily_vols = _get_prev_5days_volumes(sess, code, now_dt)
    if len(daily_vols) < 5:
        return None
    return max(lots for _, lots in daily_vols)


def fetch_intraday_top_gainers(min_pct: float = MIN_GAIN_PCT) -> list[dict]:
    """批次查詢上市盤中即時漲幅 >= min_pct，並進一步篩選今日量 > 近5日最高量。"""
    stock_list = _get_twse_stock_codes()
    if not stock_list:
        raise ValueError("無法取得上市股票代號清單")

    now_dt = datetime.now()
    name_map = dict(stock_list)
    all_codes = [c for c, _ in stock_list]
    candidates = []

    with requests.Session() as sess:
        sess.headers.update(HEADERS)
        try:
            sess.get("https://mis.twse.com.tw/stock/fibest.jsp", timeout=10)
        except Exception as exc:
            print(f"[MIS 預熱警告] {exc}")

        for i in range(0, len(all_codes), BATCH_SIZE):
            batch = all_codes[i : i + BATCH_SIZE]
            ex_ch = "|".join(f"tse_{code}.tw" for code in batch)
            try:
                resp = sess.get(
                    TWSE_MIS_URL,
                    params={"ex_ch": ex_ch, "json": "1", "delay": "0"},
                    timeout=12,
                )
                resp.raise_for_status()
                payload = resp.json()
                msg_array = payload.get("msgArray") or []

                for item in msg_array:
                    code = str(item.get("c") or "").strip()
                    name = str(item.get("n") or name_map.get(code) or "").strip()
                    prev_close = _to_float(item.get("y"))
                    last_trade = _to_float(item.get("z"))
                    today_lots = _to_float(item.get("v"))
                    cur_price = last_trade if last_trade is not None else prev_close

                    if (
                        not code
                        or not name
                        or prev_close is None
                        or prev_close <= 0
                        or cur_price is None
                    ):
                        continue

                    gain_pct = ((cur_price - prev_close) / prev_close) * 100.0
                    if gain_pct >= min_pct:
                        candidates.append(
                            {
                                "code": code,
                                "name": name,
                                "price": cur_price,
                                "gain_pct": gain_pct,
                                "today_lots": today_lots,
                            }
                        )
            except Exception as exc:
                print(f"[MIS 批次 {i // BATCH_SIZE + 1} 失敗] {exc}")

            if i + BATCH_SIZE < len(all_codes):
                time.sleep(0.25)

        candidates.sort(key=lambda x: x["gain_pct"], reverse=True)

        filtered = []
        for stock in candidates:
            t_lots = stock.get("today_lots")
            if t_lots is None or t_lots <= 0:
                continue
            max_5d_lots = _get_prev_5days_max_lots(sess, stock["code"], now_dt)
            if max_5d_lots is not None and t_lots > max_5d_lots:
                stock["max_5d_lots"] = max_5d_lots
                filtered.append(stock)
            time.sleep(0.25)

    return filtered


def _format_intraday_message(items: list[dict], updated_at: str, is_cached: bool) -> str:
    tag = "（快取備援）" if is_cached else "（盤中即時＋5日量新高）"
    header = f"【上市漲幅 ≥ {MIN_GAIN_PCT:.0f}% 且近5日最高量】共 {len(items)} 檔{tag}"
    if not items:
        return (
            f"{header}\n目前無同時符合漲幅 ≥ {MIN_GAIN_PCT:.0f}% 且近5日最高量的上市股票\n"
            f"查詢時間：{updated_at}"
        )

    lines = [header]
    for item in items:
        lines.append(
            f"{item['code']} {item['name']} {item['price']:.2f} +{item['gain_pct']:.2f}%"
        )

    lines.append(f"查詢時間：{updated_at}")
    return "\n".join(lines)


def get_intraday_gainers_reply() -> str:
    cache = _load_saved_cache()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    prev = cache.get("twse_intraday_9pct_5dvol")

    try:
        items = fetch_intraday_top_gainers(MIN_GAIN_PCT)
        cache["twse_intraday_9pct_5dvol"] = {
            "items": items,
            "updated_at": now_str,
        }
        _save_cache(cache)
        return _format_intraday_message(items, now_str, is_cached=False)
    except Exception as exc:
        print(f"[盤中抓取失敗] {exc}")
        if prev and isinstance(prev.get("items"), list):
            return _format_intraday_message(
                prev["items"],
                prev.get("updated_at", "先前紀錄"),
                is_cached=True,
            )
        return "目前暫無可用盤中漲幅與量能資料，請稍後再試。"


def get_single_stock_reply(code: str) -> str:
    code = code.strip().upper()
    now_dt = datetime.now()
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

    with requests.Session() as sess:
        sess.headers.update(HEADERS)
        try:
            sess.get("https://mis.twse.com.tw/stock/fibest.jsp", timeout=10)
        except Exception:
            pass

        resp = sess.get(
            TWSE_MIS_URL,
            params={"ex_ch": f"tse_{code}.tw", "json": "1", "delay": "0"},
            timeout=10,
        )
        resp.raise_for_status()
        msg_array = (resp.json() or {}).get("msgArray") or []
        if not msg_array:
            return f"查無上市代號 {code} 的即時資料。"

        item = msg_array[0]
        name = str(item.get("n") or "").strip() or code
        prev_close = _to_float(item.get("y"))
        last_trade = _to_float(item.get("z"))
        cur_price = last_trade if last_trade is not None else prev_close
        today_lots = _to_float(item.get("v"))

        if cur_price is None:
            return f"{code} {name} 目前無有效股價資料。"

        gain_str = ""
        if prev_close and prev_close > 0:
            pct = ((cur_price - prev_close) / prev_close) * 100.0
            sign = "+" if pct >= 0 else ""
            gain_str = f"（{sign}{pct:.2f}%）"

        today_vol_str = f"{today_lots:,.0f} 張" if today_lots is not None else "無資料"
        prev_5d = _get_prev_5days_volumes(sess, code, now_dt)

    lines = [
        f"【{code} {name}】即時行情",
        f"即時股價：{cur_price:.2f} {gain_str}",
        f"今日成交量：{today_vol_str}",
        "近5日成交量（已收盤）：",
    ]

    if prev_5d:
        for d_str, lots in prev_5d:
            lines.append(f"  • {d_str}：{lots:,.0f} 張")
        max_5d = max(v for _, v in prev_5d)
        avg_5d = sum(v for _, v in prev_5d) / len(prev_5d)
        lines.append(f"近5日最高：{max_5d:,.0f} 張｜均量：{avg_5d:,.0f} 張")
    else:
        lines.append("  • 查無近5日歷史成交量資料")

    lines.append(f"查詢時間：{now_str}")
    return "\n".join(lines)


@app.route("/", methods=["GET", "HEAD"])
def index():
    return "OK", 200


@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)

    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)

    return "OK"


@handler.add(MessageEvent, message=TextMessage)
def handle_message(event):
    text = event.message.text.strip()
    if text in ["漲停", "9", "9%"]:
        reply_text = get_intraday_gainers_reply()
    elif text.isalnum() and 4 <= len(text) <= 6:
        try:
            reply_text = get_single_stock_reply(text)
        except Exception as exc:
            print(f"[單股查詢失敗 {text}] {exc}")
            reply_text = f"查詢 {text} 時發生錯誤，請稍後再試。"
    else:
        reply_text = "請輸入股票代號（如 2330）或「9%」、「9」查詢上市強勢股。"

    line_bot_api.reply_message(
        event.reply_token,
        TextSendMessage(text=reply_text),
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
