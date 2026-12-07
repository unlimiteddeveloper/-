import os
import time
import requests
from datetime import datetime

CHANNEL_ACCESS_TOKEN = "UIfw3qxMPpjpc+eY+nYYNciCsZiQb6BNwI9pPv27pJfsfqUFkwz+p9nw3YzQtja+RqkET80a3dNVgyEmINyaNk61JSJAAY8NfVAYVj6v+CiJ4FVcby3AN5TZZWQp5oh16z+lhPUgX7qJ743mR4bgqgdB04t89/1O/w1cDnyilFU="
CHANNEL_SECRET = "8ad4f49f5cbe70f01485c7c0ca57cada"
TARGET_USER_ID = "U6f42707acb643f06f057e4c687d30671"

# 設定監控目標 (範例數值)
USD_BUY_TARGET = 32.5  # 當美金買入價高於此價格時通知
VND_BUY_TARGET = 0.00135 # 當越南盾賣出價低於此價格時通知

def get_taishin_rates():
    # 範例：實際介接需替換為銀行公開 API 或解析網頁
    # 這裡回傳模擬的即期匯率字典
    return {
        "USD_BUY": 32.6,
        "VND_SELL": 0.00132
    }

def send_line_notification(message):
    url = "https://api.line.me/v2/bot/message/push"
    headers = {
        "Authorization": f"Bearer {CHANNEL_ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }
    payload = {
        "to": TARGET_USER_ID,
        "messages": [{"type": "text", "text": message}]
    }
    response = requests.post(url, headers=headers, json=payload)
    if response.status_code == 200:
        print("通知發送成功")
    else:
        print(f"發送失敗: {response.text}")

def monitor_rates():
    print("開始監控匯率...")
    try:
        rates = get_taishin_rates()
        usd_rate = rates.get("USD_BUY")
        vnd_rate = rates.get("VND_SELL")
        
        print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 目前美金買入: {usd_rate}, 越南盾賣出: {vnd_rate}")
        
        if usd_rate and usd_rate >= USD_BUY_TARGET:
            send_line_notification(f"⚠️ 匯率警報！美金買入價已達 {usd_rate}，高於設定目標 {USD_BUY_TARGET}")
            
        if vnd_rate and vnd_rate <= VND_BUY_TARGET:
             send_line_notification(f"⚠️ 匯率警報！越南盾賣出價已達 {vnd_rate}，低於設定目標 {VND_BUY_TARGET}")
             
    except Exception as e:
        print(f"發生錯誤: {e}")

if __name__ == "__main__":
    # 設定每小時檢查一次 (3600秒)
    while True:
        monitor_rates()
        time.sleep(3600)

