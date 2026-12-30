"""交易所官方仓单实时抓取器（SHFE 上期所 / GFEX 广期所 / CME COMEX & NYMEX）。"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

import requests

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}


def fetch_shfe_daily_stocks(trade_date: str) -> dict[str, dict[str, float]]:
    """抓取上期所指定日期（YYYYMMDD）铜、白银标准仓单总量与日增减。

    返回示例：
        {
            "copper": {"total_ton": 6662.0, "change_ton": -827.0},
            "silver": {"total_kg": 1324119.0, "change_kg": 12169.0, "total_ton": 1324.119, "change_ton": 12.169},
        }
    """
    date_compact = trade_date.replace("-", "")
    url = f"https://www.shfe.com.cn/data/tradedata/future/stockdata/dailystock_{date_compact}/ZH/all.html"
    resp = requests.get(url, headers=HEADERS, timeout=12)
    resp.raise_for_status()
    resp.encoding = "utf-8"

    result: dict[str, dict[str, float]] = {}
    # 上期所 all.html 每个品种由 <div class="cell">品种名</div> 紧接其数据行组成
    target_map = {"铜": "copper", "白银": "silver"}
    markers = list(
        re.finditer(r'<div[^>]*class="cell"[^>]*>\s*(铜|白银)\s*</div>', resp.text)
    )
    for idx, match in enumerate(markers):
        cn_name = match.group(1)
        target_key = target_map[cn_name]
        if target_key in result:
            continue
        start = match.end()
        # 向后截断到下一品种表（最多 35KB，足够覆盖全部仓库行至总计行）
        chunk = resp.text[start : start + 35000]
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", chunk, re.S)
        for tr in rows:
            cells = [
                re.sub(r"<[^>]+>", "", c).strip()
                for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)
            ]
            cells = [c for c in cells if c]
            if len(cells) >= 3 and cells[0] == "总计":
                total = float(cells[1].replace(",", ""))
                change = float(cells[2].replace(",", ""))
                if target_key == "copper":
                    result["copper"] = {"total_ton": total, "change_ton": change}
                else:
                    result["silver"] = {
                        "total_kg": total,
                        "change_kg": change,
                        "total_ton": round(total / 1000.0, 3),
                        "change_ton": round(change / 1000.0, 3),
                    }
                break

    return result


def fetch_gfex_platinum_stocks(trade_date: str) -> dict[str, float] | None:
    """抓取广期所指定日期（YYYYMMDD）铂期货标准仓单小计（单位：手，1手=1千克）。"""
    date_compact = trade_date.replace("-", "")
    url = "http://www.gfex.com.cn/u/interfacesWebTdWbillWeeklyQuotes/loadList"
    resp = requests.post(
        url,
        data={"gen_date": date_compact},
        headers={**HEADERS, "Content-Type": "application/x-www-form-urlencoded"},
        timeout=12,
    )
    resp.raise_for_status()
    payload = resp.json()
    for row in payload.get("data", []):
        if row.get("varietyOrder") == "pt" and "小计" in str(row.get("variety", "")):
            return {
                "total_kg": float(row["wbillQty"]),
                "prev_kg": float(row["lastWbillQty"]),
                "change_kg": float(row["diff"]),
            }
    return None


def fetch_cme_stocks_xls() -> dict[str, Any]:
    """抓取 CME 官方每日金属库存报告（COMEX 白银 + NYMEX 铂金），需安装 xlrd。"""
    try:
        import xlrd
    except ImportError:
        return {"error": "未安装 xlrd，无法直接解析 CME .xls 报告（可运行 pip install xlrd）"}

    urls = {
        "comex_silver": "https://www.cmegroup.com/delivery_reports/Silver_stocks.xls",
        "nymex_platinum": "https://www.cmegroup.com/delivery_reports/PA-PL_Stck_Rprt.xls",
    }
    out: dict[str, Any] = {}
    for key, url in urls.items():
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
        wb = xlrd.open_workbook(file_contents=resp.content)
        sh = wb.sheet_by_index(0)
        info: dict[str, Any] = {}
        in_platinum = key == "comex_silver"
        for r in range(sh.nrows):
            first = str(sh.cell_value(r, 0)).strip().upper()
            row_text = " ".join(str(sh.cell_value(r, c)).strip() for c in range(sh.ncols))
            if key == "nymex_platinum":
                if first == "PLATINUM":
                    in_platinum = True
                elif first == "PALLADIUM":
                    break
            if not in_platinum:
                continue
            m_rep = re.search(r"Report Date:\s*([\d/]+)", row_text)
            if m_rep:
                info["report_date"] = m_rep.group(1)
            m_act = re.search(r"Activity Date:\s*([\d/]+)", row_text)
            if m_act:
                info["activity_date"] = m_act.group(1)
            if first in ("TOTAL REGISTERED", "TOTAL ELIGIBLE", "COMBINED TOTAL"):
                # 最后一个数值列为 TOTAL TODAY，第 6 列为 NET CHANGE
                nums = [
                    sh.cell_value(r, c)
                    for c in range(sh.ncols)
                    if isinstance(sh.cell_value(r, c), (int, float))
                ]
                if len(nums) >= 6:
                    tag = first.lower().replace(" ", "_")
                    info[tag] = {"total_today": float(nums[-1]), "net_change": float(nums[-3])}
        out[key] = info
    return out


def fetch_latest_exchange_stocks(as_of_date: str | None = None) -> dict[str, Any]:
    """汇总最新可用交易日的境内外交易所仓单（若当日尚未收盘，自动回退最近一个已发布交易日）。"""
    base = dt.date.fromisoformat(as_of_date) if as_of_date else dt.date.today()
    summary: dict[str, Any] = {"query_date": base.isoformat(), "shfe": None, "gfex_pt": None, "cme": None}

    for delta in range(0, 6):
        d = (base - dt.timedelta(days=delta)).strftime("%Y%m%d")
        if summary["shfe"] is None:
            try:
                data = fetch_shfe_daily_stocks(d)
                if data:
                    summary["shfe"] = {"date": d, **data}
            except Exception:
                pass
        if summary["gfex_pt"] is None:
            try:
                pt = fetch_gfex_platinum_stocks(d)
                if pt:
                    summary["gfex_pt"] = {"date": d, **pt}
            except Exception:
                pass
        if summary["shfe"] and summary["gfex_pt"]:
            break

    try:
        summary["cme"] = fetch_cme_stocks_xls()
    except Exception as exc:
        summary["cme"] = {"error": str(exc)}

    return summary
