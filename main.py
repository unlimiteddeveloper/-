import re
from bs4 import BeautifulSoup
import requests

NUM_PATTERN = re.compile(r"\d+\.\d+")
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
}


def debug_url(name: str, url: str):
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        print(f"[{name}] HTTP 狀態碼: {resp.status_code}, 網頁長度: {len(resp.text)}")
        resp.encoding = resp.apparent_encoding or "utf-8"
        soup = BeautifulSoup(resp.text, "html.parser")

        hits = []
        for el in soup.select("tr, li, div, p, span"):
            txt = el.get_text(" ", strip=True)
            if ("美金" in txt or "美元" in txt or "USD" in txt) and len(txt) <= 300:
                nums = [n for n in NUM_PATTERN.findall(txt) if 25.0 <= float(n) <= 40.0]
                if nums:
                    hits.append((nums[:4], txt[:100]))

        print(f"[{name}] 符合條件的區塊數: {len(hits)}")
        for nums, sample in hits[:5]:
            print("   ->", nums, "|", sample)
    except Exception as e:
        print(f"[{name}] 發生例外: {type(e).__name__}: {e}")


if __name__ == "__main__":
    debug_url("台新", "https://www.taishinbank.com.tw/TSB/personal/deposit/lookup/realtime/")
    debug_url("兆豐", "https://www.megabank.com.tw/personal/savings/foreign-service/forex")
