import re
from bs4 import BeautifulSoup
import requests


def get_rates():
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    }
    num_pattern = re.compile(r"\d+\.\d+")

    def extract_usd_rate(url):
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")

        for row in soup.select("tr, li, .item, div"):
            text = row.get_text(" ", strip=True)
            if ("美金" in text or "USD" in text) and len(text) < 200:
                nums = num_pattern.findall(text)
                # 排除明顯不是台幣匯率的數值（美金對台幣通常落在 25 ~ 40 之間）
                usd_twd = [n for n in nums if 25.0 <= float(n) <= 40.0]
                if usd_twd:
                    return " / ".join(usd_twd[:2])
        return "查無靜態匯率（可能為動態載入）"

    try:
        taishin_rate = extract_usd_rate(
            "https://www.taishinbank.com.tw/TSB/personal/deposit/lookup/realtime/"
        )
    except Exception:
        taishin_rate = "查詢失敗"

    try:
        mega_rate = extract_usd_rate(
            "https://www.megabank.com.tw/personal/savings/foreign-service/forex"
        )
    except Exception:
        mega_rate = "查詢失敗"

    return f"【台新銀行】美金匯率: {taishin_rate}\n【兆豐銀行】美金匯率: {mega_rate}"
