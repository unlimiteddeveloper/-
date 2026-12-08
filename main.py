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


def fetch_intraday_top_gainers(min_pct: float = MIN_GAIN_PCT) -> list[dict]:
    stock_list = _get_twse_stock_codes()
    if not stock_list
