import json
import os
import re
from datetime import datetime
from bs4 import BeautifulSoup
import requests

CACHE_FILE = "latest_rates.json"
NUM_PATTERN = re.compile(r"\d+\.\d+")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/html, */*;q=0.8",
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
    nums = NUM_PATTERN.findall(raw_text)
    valid = []
    for n in nums:
        try:
            val = float(n)
            if 25.0 <= val <= 40.0:
                valid.append(n)
        except ValueError:
            continue
    return valid


def fetch_html_usd_rate(url: str) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"

    soup = BeautifulSoup(resp.text, "html.parser")
    # 優先找表格列或較短的資料區塊，避免抓到整頁外層容器
    candidates = soup.select("tr, li, .rate-row, .currency-row")
    for el in candidates:
        text = el.get_text(" ", strip=True)
        if ("美金" in text or "USD" in text) and len(text) <= 250:
            nums = _extract_usd_twd_numbers(text)
            if nums:
                # 若同時有買入/賣出兩個數字，呈現「買 / 賣」；只有一個就呈現該值
                return " / ".join(nums[:2])

    raise ValueError("未在靜態 HTML 中找到美金匯率數值")


def get_rates() -> str:
    saved = _load_saved_rates()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    sources = {
        "taishin": {
            "name": "台新銀行",
            "url": "https://www.taishinbank.com.tw/TSB/personal/deposit/lookup/realtime/",
        },
        "mega": {
            "name": "兆豐銀行",
            "url": "https://www.megabank.com.tw/personal/savings/foreign-service/forex",
        },
    }

    output_lines = []
    updated_any = False

    for key, cfg in sources.items():
        prev_entry = saved.get(key)
        try:
            current_val = fetch_html_usd_rate(cfg["url"])
            saved[key] = {
                "rate": current_val,
                "updated_at": now_str,
            }
            updated_any = True
            output_lines.append(f"【{cfg['name']}】美金匯率: {current_val}（即時）")
        except Exception:
            # 抓不到新資料時（例如收盤後前端動態載入未抓到、或短暫逾時），退回最後一筆紀錄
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
