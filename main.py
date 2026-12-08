import os
from flask import Flask, abort, request
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, TextMessage, TextSendMessage

app = Flask(__name__)

# 1. 這裡填入「環境變數名稱」，而非金鑰本體
line_bot_api = LineBotApi(os.environ.get("LINE_CHANNEL_ACCESS_TOKEN"))
handler = WebhookHandler(os.environ.get("LINE_CHANNEL_SECRET"))


def get_rates():
    # 2. 補齊結尾引號（實際部署時再替換為真實爬蟲邏輯）
    taishin_rate = "32.85"
    mega_rate = "32.90"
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
