import os
import requests
from bs4 import BeautifulSoup
from flask import Flask, abort, request
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import MessageEvent, TextMessage, TextSendMessage

app = Flask(__name__)

line_bot_api = LineBotApi(os.environ.get("UIfw3qxMPpjpc+eY+nYYNciCsZiQb6BNwI9pPv27pJfsfqUFkwz+p9nw3YzQtja+RqkET80a3dNVgyEmINyaNk61JSJAAY8NfVAYVj6v+CiJ4FVcby3AN5TZZWQp5oh16z+lhPUgX7qJ743mR4bgqgdB04t89/1O/w1cDnyilFU="))
handler = WebhookHandler(os.environ.get("8ad4f49f5cbe70f01485c7c0ca57cada"))


def get_rates():
    # 實際部署時請替換為正確的網頁爬蟲邏輯
    taishin_rate = "32.85"
    mega_rate = "32.90"
    return f"【臺新銀行】美金匯率: {taishin_rate}，【兆豐銀行】美金匯率: {mega_rate}"
