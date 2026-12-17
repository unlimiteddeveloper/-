from datetime import datetime
import html
import json
import os
import re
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
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
}


def _load_cache() -> dict:
    with _CACHE_LOCK:
        if not os.path.exists(CACHE_FILE):
            return {}
        try:
            with open(CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception as exc:
            print(f"[FX 快取讀取失敗] {exc}")
            return {}


def _save_cache(data: dict) -> None:
    with _CACHE_LOCK:
        try:
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            print(f"[FX 快取寫入失敗] {exc}")


def _html_to_lines(raw_html: str) -> list[str]:
    """將 HTML 轉為純文字行列表。"""
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
    cleaned = re.sub(
        r"</?(tr|td|th|li|p|div|span|br|h[1-6]|section|article)[^>]*>",
        "\n",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    lines = []
    for line in cleaned.splitlines():
        compact = re.sub(r"\s+", " ", line).strip()
        if compact:
            lines.append(compact)
    return lines


def _extract_bank_buy_rate(lines: list[str], tag: str) -> float | None:
    """從包含 USD / 美金 / 美元 的段落中萃取「銀行買入」（你賣給銀行）匯率。"""
    pattern = re.compile(r"\b(?:2\d|3\d|4\d)\.\d{2,5}\b")
    for idx, line in enumerate(lines):
        upper = line.upper()
        if "USD" in upper or "美金" in line or "美元" in line:
            window = " ".join(lines[idx : min(len(lines), idx + 12)])
            candidates: list[float] = []
            for m in pattern.findall(window):
                val = float(m)
                if 25.0 <= val <= 45.0:
                    candidates.append(val)

            if candidates:
                # 去重並保序；銀行買入通常低於銀行賣出，取候選數字中的最小值
                unique_vals = sorted(set(candidates))
                chosen = unique_vals[0]
                print(f"[{tag} 候選匯率] 採用買入={chosen}（候選清單={unique_vals}）")
                return chosen
    return None


def fetch_mega_usd_spot_buy() -> float | None:
    """抓取兆豐銀行美金買入匯率。"""
    page_url = "https://www.megabank.com.tw/personal/savings/foreign-service/forex"
    try:
        resp = requests.get(page_url, headers=HEADERS, timeout=10)
        resp.encoding = resp.apparent_encoding or "utf-8"
        print("[兆豐網頁除錯]", resp.status_code, resp.headers.get("Content-Type"), len(resp.text))
        resp.raise_for_status()
        lines = _html_to_lines(resp.text)
        rate = _extract_bank_buy_rate(lines, "兆豐")
        if rate is not None:
            return rate
        print("[兆豐網頁解析失敗] 未抓到 USD 買入數值")
    except Exception as exc:
        print(f"[兆豐網頁抓率失敗] {exc}")
    return None


def fetch_fubon_usd_spot_buy() -> float | None:
    """抓取富邦銀行美金買入匯率。"""
    url = "https://www.fubon.com/banking/personal/deposit/exchange_rate/exchange_rate_tw.htm"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.encoding = resp.apparent_encoding or "utf-8"
        print("[富邦除錯]", resp.status_code, resp.headers.get("Content-Type"), len(resp.text))
        resp.raise_for_status()
        lines = _html_to_lines(resp.text)
        rate = _extract_bank_buy_rate(lines, "富邦")
        if rate is not None:
            return rate
        print("[富邦解析失敗] 未抓到 USD 買入數值")
    except Exception as exc:
        print(f"[富邦抓率失敗] {exc}")
    return None


def fetch_obank_usd_spot_buy() -> float | None:
    """抓取王道銀行美金買入匯率。"""
    url = "https://www.o-bank.com/zh-tw/retail/cm/ratemain/cm-fxrate"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.encoding = resp.apparent_encoding or "utf-8"
        print("[王道除錯]", resp.status_code, resp.headers.get("Content-Type"), len(resp.text))
        resp.raise_for_status()
        lines = _html_to_lines(resp.text)
        rate = _extract_bank_buy_rate(lines, "王道")
        if rate is not None:
            return rate
        print("[王道解析失敗] 未抓到 USD 買入數值")
    except Exception as exc:
        print(f"[王道抓率失敗] {exc}")
    return None


def _resolve_bank_rate(
    cache: dict,
    key_prefix: str,
    fetched_rate: float | None,
    now_str: str,
) -> tuple[float | None, str | None, bool]:
    """回傳 (可用匯率, 更新時間, 是否寫入新快取)。"""
    rate_key = f"{key_prefix}_usd_spot_buy"
    time_key = f"{key_prefix}_updated_at"

    if fetched_rate is not None:
        cache[rate_key] = fetched_rate
        cache[time_key] = now_str
        return fetched_rate, now_str, True

    if rate_key in cache and isinstance(cache[rate_key], (int, float)):
        return float(cache[rate_key]), cache.get(time_key), False

    return None, None, False


def get_usd_spot_reply() -> str:
    """回傳美金銀行買入（你賣給銀行）匯率訊息。"""
    cache = _load_cache()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")

    banks = [
        ("兆豐銀行（買入）", "mega", fetch_mega_usd_spot_buy()),
        ("富邦銀行（買入）", "fubon", fetch_fubon_usd_spot_buy()),
        ("王道銀行（買入）", "obank", fetch_obank_usd_spot_buy()),
    ]

    any_updated = False
    lines = ["💵 美金匯率（銀行買入／你賣出）", f"查詢時間：{now_str}", ""]

    for label, prefix, raw_rate in banks:
        rate, updated_at, updated = _resolve_bank_rate(cache, prefix, raw_rate, now_str)
        if updated:
            any_updated = True

        if isinstance(rate, (int, float)):
            cached_note = f"（快取 {updated_at}）" if raw_rate is None and updated_at else ""
            lines.append(f"• {label}：{rate:.4f}{cached_note}")
        else:
            lines.append(f"• {label}：暫無即時資料")

    if any_updated:
        _save_cache(cache)

    lines.append("")
    lines.append("（若當下未能即時取得，將顯示最近一次成功快取）")
    return "\n".join(lines)
