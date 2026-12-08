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


def _get_prev_5days_max_lots(sess: requests.Session, code: str, now_dt: datetime) -> float | None:
    """取得該股票過去 5 個已收盤交易日的最高成交量（單位：張）。"""
    today_str = now_dt.strftime("%Y/%m/%d")
    daily_lots: list[float] = []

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
                    daily_lots.append(shares / 1000.0)
        except Exception as exc:
            print(f"[歷史量查詢失敗 {code} offset={month_offset}] {exc}")

        if len(daily_lots) >= 5:
            break
        time.sleep(0.2)

    if len(daily_lots) < 5:
        return None
    return max(daily_lots[-5:])


def fetch_intraday_top_gainers(min_pct: float = MIN_GAIN_PCT) -> list[dict]:
    """批次查詢上市盤中即時漲幅 >= min_pct，並進一步篩選今日量 > 近5日最高量。"""
    stock_list = _get_twse_stock_codes()
    if not stock_list:
        raise ValueError("無法取得上市股票代號清單")

    now_dt = datetime.now
