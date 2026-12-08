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
TWSE_STOCK_DAY_ALL_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
MIN_GAIN_PCT = 9.0
MAX_DISPLAY_ITEMS = 20

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, */*;q=0.8",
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


def fetch_twse_top_gainers(min_pct: float = MIN_GAIN_PCT) -> list[dict]:
    resp = requests.get(TWSE_STOCK_DAY_ALL_URL, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    rows = resp.json()
    if not isinstance(rows, list):
        raise ValueError("TWSE 回傳格式非清單")

    results = []
    for row in rows:
        code = str(row.get("Code", "")).strip()
        name = str(row.get("Name", "")).strip()
        close_price = _to_float(row.get("ClosingPrice"))
        change_val = _to_float(row.get("Change"))

        if not code or not name or close_price is None or change_val is None:
            continue
        if change_val <= 0:
            continue

        prev_close = close_price - change_val
        if prev_close <= 0:
            continue

        gain_pct = (change_val / prev_close) * 100.0
        if gain_pct >= min_pct:
            results.append(
                {
                    "code": code,
                    "name": name,
                    "price": close_price,
                    "gain_pct": gain_pct,
                }
            )

    results.sort(key=lambda x: x["gain_pct"], reverse=True)
    return results


def _format_gainers_message(items: list[dict], updated_at: str, is_cached: bool) -> str:
    header = (
        f"【上市漲幅 ≥ {MIN_GAIN_PCT:.0f}%】共 {len(items)} 檔"
        + ("（最後快取）" if is_cached else "（即時/最新收盤）")
    )
    if not items:
        return f"{header}\n目前無符合漲幅 ≥ {MIN_GAIN_PCT:.0f}% 的上市股票\n更新時間：{updated_at}"

    shown = items[:MAX_DISPLAY_ITEMS]
    lines = [header]
    for item in shown:
        lines.append(
            f"{item['code']} {item['name']} {item['price']:.2f} +{item['gain_pct']:.2f}%"
        )

    if len(items) > MAX_DISPLAY_ITEMS:
        lines.append(f"...（僅顯示前 {MAX_DISPLAY_ITEMS} 檔，共 {len(items)} 檔）")

    lines.append(f"更新時間：{updated_at}")
    return "\n".join(lines)


def get_twse_gainers_reply() -> str:
    cache = _load_saved_cache()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    prev = cache.get("twse_gain_9pct")

    try:
        items = fetch_twse_top_gainers(MIN_GAIN_PCT)
        cache["twse_gain_9pct"] = {
            "items": items,
            "updated_at": now_str,
        }
        _save_cache(cache)
        return _format_gainers_message(items, now_str, is_cached=False)
    except Exception as exc:
        print(f"[TWSE 抓取失敗] {exc}")
        if prev and isinstance(prev.get("items"), list):
            return _format_gainers_message(
                prev["items"],
                prev.get("updated_at", "先前紀錄"),
                is_cached=True,
            )
        return "目前暫無可用上市漲幅資料，請稍後再試。"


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
    if text in ["漲停", "9%", "漲幅", "上市", "匯率查詢", "美金"]:
        reply_text = get_twse_gainers_reply()
    else:
        reply_text = "請輸入「漲停」或「9%」查詢上市漲幅 ≥ 9% 股票。"

    line_bot_api.reply_message(
        event.reply_token,
        TextSendMessage(text=reply_text),
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
