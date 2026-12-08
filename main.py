import os
from bs4 import BeautifulSoup
from flask import Flask, abort, request
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, TextMessage, TextSendMessage
import requests

app = Flask(__name__)

# 1. 這裡填入「環境變數名稱」，而非金鑰本體
line_bot_api = LineBotApi(os.environ.get("LINE_CHANNEL_ACCESS_TOKEN"))
handler = WebhookHandler(os.environ.get("LINE_CHANNEL_SECRET"))


def get_rates():
    headers = {"User-Agent": "Mozilla/5.0"}

    def fetch_rate(url):
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")
        for row in soup.select("table tr"):
            text = row.get_text(" ", strip=True)
            if "美金" in text or "USD" in text:
                cols = [c.get_text(strip=True) for c in row.select("td, th") if c.get_text(strip=True)]
                if len(cols) >= 2:
                    return cols[1]
        return "查無資料"

    try:
        taishin_rate = fetch_rate("https://www.taishinbank.com.tw/TSB/personal/deposit/lookup/realtime/")
    except Exception:
        taishin_rate = "查詢失敗"

    try:
        mega_rate = fetch_rate("https://www.megabank.com.tw/personal/savings/foreign-service/forex")
    except Exception:
        mega_rate = "查詢失敗"

    return f"【台新銀行】美金匯率: {taishin_rate}\n【兆豐銀行】美金匯率: {mega_rate}"


# 3. 補上 LINE Webhook 接收端點
@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)

    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)

    return "OK"


# 4. 補上收到文字訊息時的回覆處理
@handler.add(MessageEvent, message=TextMessage)
def handle_message(event):
    if event.message.text.strip() in ["匯率查詢", "美金", "interest"]:
        reply_text = get_rates()
    else:
        reply_text = "請輸入「匯率查詢」或「美金」來查詢最新報價。"

    line_bot_api.reply_message(
        event.reply_token,
        TextSendMessage(text=reply_text)
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
