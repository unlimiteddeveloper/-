from datetime import timedelta

TWSE_STOCK_DAY_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"


def _month_str(dt: datetime, offset_months: int = 0) -> str:
    year = dt.year
    month = dt.month + offset_months
    while month <= 0:
        month += 12
        year -= 1
    while month > 12:
        month -= 12
        year += 1
    return f"{year:04d}{month:02d}01"


def _get_prev_5days_max_lots(sess: requests.Session, code: str) -> float | None:
    """取得股票過去 5 個交易日（不含今天）的最高成交量（單位：張）。"""
    today_str = datetime.now().strftime("%Y/%m/%d")
    daily_lots: list[float] = []

    for month_offset in (0, -1):
        params = {
            "date": _month_str(datetime.now(), month_offset),
            "stockNo": code,
            "response": "json",
        }
        try:
            resp = sess.get(TWSE_STOCK_DAY_URL, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if data.get("stat") != "OK":
                continue

            for row in data.get("data") or []:
                # row[0]: 日期(民國年, 如 115/12/08), row[1]: 成交股數
                roc_date = str(row[0]).strip()
                parts = roc_date.split("/")
                if len(parts) == 3 and parts[0].isdigit():
                    ad_date = f"{int(parts[0]) + 1911:04d}/{parts[1]}/{parts[2]}"
                    if ad_date >= today_str:
                        continue  # 排除今天或未來日期，只取歷史已收盤交易日
                shares = _to_float(row[1])
                if shares is not None and shares > 0:
                    daily_lots.append(shares / 1000.0)
        except Exception as exc:
            print(f"[歷史量查詢失敗 {code} offset={month_offset}] {exc}")

        if len(daily_lots) >= 5:
            break
        time.sleep(0.2)

    if len(daily_lots) < 5:
        return None  # 不足 5 個歷史交易日資料時保守略過
    return max(daily_lots[-5:])
