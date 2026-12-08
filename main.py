import json
import os
import re
from datetime import datetime
from bs4 import BeautifulSoup
from flask import Flask, abort, request
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, TextMessage, TextSendMessage
import requests

app = Flask(__name__)

line_bot_api = LineBotApi(os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", ""))
handler = WebhookHandler(os.environ.get("LINE_CHANNEL_SECRET", ""))

CACHE_FILE = "latest_rates.json"
NUM_PATTERN = re.compile(r"\d+\.\d+")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/html, */*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
}


def _load_saved_rates() -> dict:
    if os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            print(f"[快取讀取失敗] {exc}")
    return {}


def _save_rates(data: dict) -> None:
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[快取寫入失敗] {exc}")


def _extract_usd_buy_number(raw_text: str) -> str | None:
    """從包含美金/USD 的文字中，抽出合理的買進匯率（第一個符合區間的數值）。"""
    for n in NUM_PATTERN.findall(raw_text):
        try:
            val = float(n)
            if 25.0 <= val <= 40.0:
                return f"{val:.4f}"
        except ValueError:
            continue
    return None


def _parse_buy_rate_from_html(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    # 優先找表格列或較短的資料區塊，避免抓到整頁外層
    for el in soup.select("tr, li, div, p, span, td"):
        text = el.get_text(" ", strip=True)
        if ("美金" in text or "美元" in text or "USD" in text) and len(text) <= 220:
            buy_rate = _extract_usd_buy_number(text)
            if buy_rate:
                return buy_rate
    return None


def fetch_bank_usd_buy_rate(name: str, urls: list[str]) -> str:
    last_err = None
    for url in urls:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=12)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or "utf-8"

            buy_rate = _parse_buy_rate_from_html(resp.text)
            if buy_rate:
                return buy_rate
        except Exception as exc:
            last_err = exc
            print(f"[{name}] 抓取 {url} 失敗: {exc}")

    raise ValueError(f"{name} 未取得美金買進匯率 ({last_err})")


def get_rates() -> str:
    saved = _load_saved_rates()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    banks = {
        "taishin_buy": {
            "name": "台新銀行",
            "urls": [
                "https://www.taishinbank.com.tw/TSB/personal/deposit/lookup/realtime/",
            ],
        },
        "mega_buy": {
            "name": "兆豐銀行",
            "urls": [
                "https://www.megabank.com.tw/personal/savings/foreign-service/forex",
                "https://www.megabank.com.tw/",
            ],
        },
    }

    lines = []
    updated = False

    for key, cfg in banks.items():
        prev = saved.get(key)
        try:
            buy_val = fetch_bank_usd_buy_rate(cfg["name"], cfg["urls"])
            saved[key] = {
                "rate": buy_val,
                "updated_at": now_str,
            }
            updated = True
            lines.append(f"【{cfg['name']}】美金買進匯率: {buy_val}（即時）")
        except Exception as exc:
            print(f"[{cfg['name']}] 抓不到新買進匯率: {exc}")
            if prev and prev.get("rate"):
                lines.append(
                    f"【{cfg['name']}】美金買進匯率: {prev['rate']}（最後紀錄於 {prev.get('updated_at', '先前紀錄')}）"
                )
            else:
                lines.append(f"【{cfg['name']}】美金買進匯率: 暫無可用資料")

    if updated:
        _save_rates(saved)

    return "\n".join(lines)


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
    if event.message.text.strip() in ["匯率查詢", "美金", "interest"]:
        reply_text = get_rates()
    else:
        reply_text = "請輸入「匯率查詢」或「美金」來查詢最新報價。"

    line_bot_api.reply_message(
        event.reply_token,
        TextSendMessage(text=reply_text),
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
