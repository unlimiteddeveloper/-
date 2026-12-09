from datetime import datetime
import json
import os
import re
import threading
import requests
from bs4 import BeautifulSoup

CACHE_FILE = "fx_cache.json"
_CACHE_LOCK = threading.Lock()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8",
}


def _load_cache() -> dict:
    with _CACHE_LOCK:
        if not os.path.exists(CACHE_FILE):
            return {}
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}


def _save_cache(data: dict) -> None:
    with _CACHE_LOCK:
        try:
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            print(f"[FX 快取寫入失敗] {exc}")


def _debug_fetch_urls(bank_name: str, urls: list[str]) -> float | None:
    for url in urls:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=10)
            print(f"[{bank_name}] URL={url} STATUS={resp.status_code} LEN={len(resp.text)}")
            resp.raise_for_status()

            soup = BeautifulSoup(resp.text, "html.parser")
            for tr in soup.find_all("tr"):
                row_text = " ".join(tr.get_text(" ", strip=True).split())
                if "美元" in row_text or "USD" in row_text.upper() or "銀行買入" in row_text:
                    print(f"[{bank_name} TR TEXT] {row_text}")
                    print(f"[{bank_name} TR HTML] {str(tr)[:300]}")
                    nums = re.findall(r"\b(?:2[5-9]|3[0-9]|4[0-5])\.\d{2,4}\b", row_text)
                    if nums:
                        return float(nums[0])

            rate_snippets = re.findall(r".{0,25}(?:2[8-9]|3[0-5])\.\d{2,4}.{0,25}", resp.text)
            if rate_snippets:
                print(f"[{bank_name} SNIPPETS] {rate_snippets[:5]}")

            full_text = " ".join(soup.get_text(" ", strip=True).split())
            m = re.search(r"(?:美元|USD)[^\d]{0,50}((?:2[5-9]|3[0-9]|4[0-5])\.\d{2,4})", full_text, re.I)
            if m:
                start = max(0, m.start() - 30)
                end = min(len(full_text), m.end() + 60)
                print(f"[{bank_name} TEXT] {full_text[start:end]}")
                return float(m.group(1))
        except Exception as exc:
            print(f"[{bank_name} 抓率失敗 {url}] {exc}")
    return None


def fetch_mega_usd_spot_buy() -> float | None:
    urls = [
        "https://www.megabank.com.tw/personal/savings/foreign-service/forex",
        "https://www.megabank.com.tw/",
    ]
    return _debug_fetch_urls("兆豐", urls)


def fetch_taishin_usd_spot_buy() -> float | None:
    urls = [
        "https://www.taishinbank.com.tw/TSB/personal/trial/foreign/",
    ]
    return _debug_fetch_urls("台新", urls)


def get_usd_spot_reply() -> str:
    """回傳兆豐與台新銀行美金即期買進匯率訊息。"""
    cache = _load_cache()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    mega_rate = fetch_mega_usd_spot_buy()
    taishin_rate = fetch_taishin_usd_spot_buy()

    updated = False
    if mega_rate is not None:
        cache["mega_usd_spot_buy"] = mega_rate
        cache["mega_updated_at"] = now_str
        updated = True
    elif "mega_usd_spot_buy" in cache:
        mega_rate = cache["mega_usd_spot_buy"]

    if taishin_rate is not None:
        cache["taishin_usd_spot_buy"] = taishin_rate
        cache["taishin_updated_at"] = now_str
        updated = True
    elif "taishin_usd_spot_buy" in cache:
        taishin_rate = cache["taishin_usd_spot_buy"]

    if updated:
        _save_cache(cache)

    lines = ["💵 美金即期買進匯率", f"查詢時間：{now_str}", ""]
    lines.append(
        f"• 兆豐銀行：{mega_rate:.4f}" if isinstance(mega_rate, (int, float)) else "• 兆豐銀行：暫無即時資料"
    )
    lines.append(
        f"• 台新銀行：{taishin_rate:.4f}" if isinstance(taishin_rate, (int, float)) else "• 台新銀行：暫無即時資料"
    )

    if cache.get("mega_updated_at") or cache.get("taishin_updated_at"):
        lines.append("")
        lines.append("（若某家當下未能即時取得，將顯示最近一次成功快取）")

    return "\n".join(lines)
