from datetime import datetime
import json
import os
import threading
import requests

CACHE_FILE = "fx_cache.json"
_CACHE_LOCK = threading.Lock()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*;q=0.8",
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


def fetch_mega_usd_spot_buy() -> float | None:
    """透過兆豐端點抓取美金即期買進匯率並印出除錯資訊。"""
    url = "https://www.megabank.com.tw/api/sc/RateExchange/Get_Fx_Currency"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        print(
            "[兆豐除錯]",
            resp.status_code,
            resp.headers.get("Content-Type"),
            repr(resp.text[:200]),
        )
        resp.raise_for_status()
        data = resp.json()

        for item in data.get("lists", []):
            if item.get("currency_en") == "USD" or "美金" in item.get("currency_name", ""):
                rate = item.get("spot_buy") or item.get("buy")
                if rate:
                    return float(rate)
    except Exception as exc:
        print(f"[兆豐 API 抓率失敗] {exc}")
    return None


def fetch_bot_usd_spot_buy() -> float | None:
    """抓取台灣銀行公開牌告 CSV 的美金即期買進匯率。"""
    url = "https://rate.bot.com.tw/xrt/flcsv/0/day"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        lines = resp.text.strip().split("\n")
        for line in lines:
            parts = line.split(",")
            if len(parts) > 12 and "USD" in parts[0]:
                rate_str = parts[11].replace('"', "").strip()
                return float(rate_str)
    except Exception as exc:
        print(f"[台銀 CSV 抓率失敗] {exc}")
    return None


def get_usd_spot_reply() -> str:
    """回傳美金即期買進匯率訊息。"""
    cache = _load_cache()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    mega_rate = fetch_mega_usd_spot_buy()
    bot_rate = fetch_bot_usd_spot_buy()

    updated = False
    if mega_rate is not None:
        cache["mega_usd_spot_buy"] = mega_rate
        cache["mega_updated_at"] = now_str
        updated = True
    elif "mega_usd_spot_buy" in cache:
        mega_rate = cache["mega_usd_spot_buy"]

    if bot_rate is not None:
        cache["bot_usd_spot_buy"] = bot_rate
        cache["bot_updated_at"] = now_str
        updated = True
    elif "bot_usd_spot_buy" in cache:
        bot_rate = cache["bot_usd_spot_buy"]

    if updated:
        _save_cache(cache)

    lines = ["💵 美金即期買進匯率", f"查詢時間：{now_str}", ""]
    lines.append(
        f"• 兆豐銀行：{mega_rate:.4f}"
        if isinstance(mega_rate, (int, float))
        else "• 兆豐銀行：暫無即時資料"
    )
    lines.append(
        f"• 台灣銀行即期參考：{bot_rate:.4f}"
        if isinstance(bot_rate, (int, float))
        else "• 台灣銀行即期參考：暫無即時資料"
    )

    if cache.get("mega_updated_at") or cache.get("bot_updated_at"):
        lines.append("")
        lines.append("（若當下未能即時取得，將顯示最近一次成功快取）")

    return "\n".join(lines)
