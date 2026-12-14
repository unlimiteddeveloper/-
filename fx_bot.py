def fetch_mega_usd_spot_buy() -> float | None:
    """透過兆豐官方 API 抓取美金即期買進匯率。"""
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
