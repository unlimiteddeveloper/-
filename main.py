import json
import os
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


def fetch_usd_twd() -> tuple[str, str]:
    """
    取得即時 USD -> TWD 匯率（收盤或非交易時段也會回傳最新報價）。
    回傳：(匯率字串, 來源名稱)
    """
    providers = [
        (
            "Frankfurter",
            "https://api.frankfurter.app/latest?from=USD&to=TWD",
            lambda d: f"{float(d['rates']['TWD']):.4f}",
        ),
        (
            "Open-ER-API",
            "https://open.er-api.com/v6/latest/USD",
            lambda d: f"{float(d['rates']['TWD']):.4f}",
        ),
    ]

    last_err = None
    for name, url, parser in providers:
        try:
            resp = requests.get(url, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            rate_str = parser(data)
            return rate_str, name
        except Exception as exc:
            last_err = exc
            print(f"[{name}] 抓取失敗: {exc}")

    raise RuntimeError(f"所有匯率來源皆失敗: {last_err}")


def get_rates() -> str:
    saved = _load_saved_rates()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    prev = saved.get("usd_twd")

    try:
        rate_str, source_name = fetch_usd_twd()
        saved["usd_twd"] = {
            "rate": rate_str,
            "source": source_name,
            "updated_at": now_str,
        }
        _save_rates(saved)
        return (
            f"【美金即時匯率 (USD/TWD)】: {rate_str}（{source_name}）\n"
            f"更新時間：{now_str}"
        )
    except Exception as exc:
        print(f"[get_rates] 無法取得新匯率: {exc}")
        if prev and prev.get("rate"):
            return (
                f"【美金匯率 (USD/TWD)】: {prev['rate']}（最後收盤/紀錄價格）\n"
                f"最後紀錄時間：{prev.get('updated_at', '未知')}"
            )
        return "目前暫無可用匯率資料，請稍後再試。"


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
