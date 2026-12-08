import os
import time
from bs4 import BeautifulSoup
from flask import Flask, abort, request
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, TextMessage, TextSendMessage
import requests

app = Flask(__name__)

line_bot_api = LineBotApi(os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", ""))
handler = WebhookHandler(os.environ.get("LINE_CHANNEL_SECRET", ""))

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

# 簡單記憶體快取（秒）
CACHE_TTL = 60
_rate_cache = {"expires_at": 0.0, "text": None}


def fetch_taishin_usd() -> str:
    """動態抓取台新銀行美金即時匯率（需依實際網頁 DOM 調整選擇器）"""
    url = "https://www.taishinbank.com.tw/TSB/personal/deposit/lookup/realtime/"
    resp = requests.get(url, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    resp.encoding = "utf-8"

    soup = BeautifulSoup(resp.text, "html.parser")
    # 依實際頁面表格列尋找包含「美金」或「USD」的列
    for row in soup.select("table tr"):
        row_text = row.get_text(" ", strip=True)
        if "美金" in row_text or "USD" in row_text:
            cols = [c.get_text(strip=True) for c in row.select("td, th") if c.get_text(strip=True)]
            if len(cols) >= 3:
                # 常見欄位順序：幣別、現金買入/賣出、即期買入/賣出（視實際表格調整 index）
                return f"即期買/賣：{cols[1]} / {cols[2]}"

    raise ValueError("無法在台新匯率頁面找到美金資料")


def fetch_mega_usd() -> str:
    """動態抓取兆豐銀行美金即時匯率（需依實際網頁 DOM 調整選擇器）"""
    url = "https://www.megabank.com.tw/personal/fund/forex/foreign-exchange-rate"
    resp = requests.get(url, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    resp.encoding = "utf-8"

    soup = BeautifulSoup(resp.text, "html.parser")
    for row in soup.select("table tr"):
        row_text = row.get_text(" ", strip=True)
        if "美金" in row_text or "USD" in row_text:
            cols = [c.get_text(strip=True) for c in row.select("td, th") if c.get_text(strip=True)]
            if len(cols) >= 3:
                return f"即期買/賣：{cols[1]} / {cols[2]}"

    raise ValueError("無法在兆豐匯率頁面找到美金資料")


def get_rates(force_refresh: bool = False) -> str:
    now = time.time()
    if not force_refresh and _rate_cache["text"] and now < _rate_cache["expires_at"]:
        return _rate_cache["text"]

    try:
        taishin_info = fetch_taishin_usd()
    except Exception as exc:
        taishin_info = f"查詢失敗（{exc}）"

    try:
        mega_info = fetch_mega_usd()
    except Exception as exc:
        mega_info = f"查詢失敗（{exc}）"

    result = (
        f"【台新銀行】美金匯率：{taishin_info}\n"
        f"【兆豐銀行】美金匯率：{mega_info}"
    )
    _rate_cache["text"] = result
    _rate_cache["expires_at"] = now + CACHE_TTL
    return result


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
    user_text = event.message.text.strip()
    if user_text in ["匯率查詢", "美金", "interest"]:
        reply_text = get_rates()
    elif user_text in ["強制更新匯率", "刷新匯率"]:
        reply_text = get_rates(force_refresh=True)
    else:
        reply_text = "請輸入「匯率查詢」或「美金」來查詢最新報價。"

    line_bot_api.reply_message(
        event.reply_token,
        TextSendMessage(text=reply_text)
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
