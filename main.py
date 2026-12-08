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
        except Exception:
            pass
    return {}


def _save_rates(data: dict) -> None:
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _extract_usd_twd_numbers(raw_text: str) -> list[str]:
    valid = []
    for n in NUM_PATTERN.findall(raw_text):
        try:
            val = float(n)
            if 25.0 <= val <= 40.0:
                valid.append(n)
        except ValueError:
            continue
    return valid


def _parse_html_for_usd(html: str) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for el in soup.select("tr, li, div, p, span, td"):
        text = el.get_text(" ", strip=True)
        if ("美金" in text or "美元" in text or "USD" in text) and len(text) <= 220:
            nums = _extract_usd_twd_numbers(text)
            if nums:
                return " / ".join(nums[:2])
    return None


def fetch_bank_usd_rate(name: str, urls: list[str]) -> str:
    last_err = None
    for url in urls:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=12)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or "utf-8"

            # 若回傳本身是 JSON，嘗試在文字中找 USD 附近數值
            content_type = resp.headers.get("Content-Type", "")
            if "application/json" in content_type or resp.text.lstrip().startswith(("{", "[")):
                nums = _extract_usd_twd_numbers(resp.text)
                if nums:
                    return " / ".join(nums[:2])

            parsed = _parse_html_for_usd(resp.text)
            if parsed:
                return parsed
        except Exception as exc:
            last_err = exc
            print(f"[{name}] 抓取 {url} 失敗: {exc}")

    raise ValueError(f"{name} 無法取得美金匯率 ({last_err})")


def get_rates() -> str:
    saved = _load_saved_rates()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    sources = {
        "taishin": {
            "name": "台新銀行",
            "urls": [
                "https://www.taishinbank.com.tw/TSB/personal/deposit/lookup/realtime/",
            ],
        },
        "mega": {
            "name": "兆豐銀行",
            "urls": [
                "https://www.megabank.com.tw/personal/savings/foreign-service/forex",
                "https://www.megabank.com.tw/personal/fund/forex/foreign-exchange-rate",
            ],
        },
    }

    output_lines = []
    updated_any = False

    for key, cfg in sources.items():
        prev_entry = saved.get(key)
        try:
            current_val = fetch_bank_usd_rate(cfg["name"], cfg["urls"])
            saved[key] = {"rate": current_val, "updated_at": now_str}
            updated_any = True
            output_lines.append(f"【{cfg['name']}】美金匯率: {current_val}（即時）")
        except Exception as exc:
            print(f"[{cfg['name']}] 最終未抓到新資料: {exc}")
            if prev_entry and prev_entry.get("rate"):
                last_val = prev_entry["rate"]
                last_time = prev_entry.get("updated_at", "先前紀錄")
                output_lines.append(
                    f"【{cfg['name']}】美金匯率: {last_val}（最後紀錄於 {last_time}）"
                )
            else:
                output_lines.append(f"【{cfg['name']}】美金匯率: 暫無可用資料")

    if updated_any:
        _save_rates(saved)

    return "\n".join(output_lines)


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
