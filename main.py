import os
from flask import Flask, abort, request
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, TextMessage, TextSendMessage
import stock_bot
import fx_bot

app = Flask(__name__)

line_bot_api = LineBotApi(os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", ""))
handler = WebhookHandler(os.environ.get("LINE_CHANNEL_SECRET", ""))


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
    text = (event.message.text or "").strip()

    if text in ["匯率查詢", "匯率", "美金", "美元"]:
        try:
            reply_text = fx_bot.get_usd_spot_reply()
        except Exception as exc:
            print(f"[匯率查詢失敗] {exc}")
            reply_text = "查詢美金匯率時發生錯誤，請稍後再試。"
    elif text in ["漲停", "9", "9%"]:
        try:
            reply_text = stock_bot.get_intraday_gainers_reply()
        except Exception as exc:
            print(f"[強勢股查詢失敗] {exc}")
            reply_text = "查詢上市強勢股時發生錯誤，請稍後再試。"
    elif text.isascii() and text.isalnum() and 4 <= len(text) <= 6:
        try:
            reply_text = stock_bot.get_single_stock_reply(text)
        except Exception as exc:
            print(f"[單股查詢失敗 {text}] {exc}")
            reply_text = f"查詢 {text} 時發生錯誤，請稍後再試。"
    else:
        reply_text = (
            "請輸入：\n"
            "• 股票代號（如 2330）查單股\n"
            "• 「9」或「9%」查上市強勢股\n"
            "• 「匯率查詢」查美金即期買進"
        )

    line_bot_api.reply_message(
        event.reply_token,
        TextSendMessage(text=reply_text),
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
