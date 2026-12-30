"""Excel 数据读取、清洗校验、缺失交易日审计与分位数计算模块。"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

import openpyxl


@dataclass
class SpreadPoint:
    date: str  # YYYY-MM-DD
    near_export: float | None
    near_import: float | None
    far_export: float | None
    far_import: float | None


@dataclass
class CommoditySeries:
    key: str
    name: str
    card_title: str
    slide_title: str
    short_char: str
    code: str
    unit_short: str
    unit_full: str
    decimals: int
    y_decimals: int
    bar_color: str
    badge_bg: str
    badge_border: str
    badge_text: str
    sheet_name: str
    near_contract: str
    far_contract: str
    points: list[SpreadPoint]  # chronological ascending (oldest -> newest)
    latest_date: str
    latest_import: float
    latest_export: float
    prev_import: float | None
    prev_export: float | None
    import_percentile: int
    import_y_min: float
    import_y_max: float
    export_y_min: float
    export_y_max: float
    missing_weekdays: list[str]
    null_cells: list[str]


def _parse_date(val: Any) -> dt.date | None:
    if val is None:
        return None
    if isinstance(val, dt.datetime):
        return val.date()
    if isinstance(val, dt.date):
        return val
    s = str(val).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(",", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _compute_y_bounds(values: list[float]) -> tuple[float, float]:
    """还原原图 Y 轴留白公式：下扩 18% 振幅，上扩 24% 振幅。"""
    if not values:
        return (-1.0, 1.0)
    vmin, vmax = min(values), max(values)
    span = vmax - vmin
    if span == 0:
        span = abs(vmax) * 0.2 or 1.0
    return (vmin - 0.18 * span, vmax + 0.24 * span)


def _find_missing_weekdays(dates: list[dt.date]) -> list[str]:
    """找出首尾日期之间缺席的工作日（含节假日提示，便于后续 Phase 2 补缺核对）。"""
    if len(dates) < 2:
        return []
    present = set(dates)
    cur = min(dates)
    end = max(dates)
    missing: list[str] = []
    while cur <= end:
        if cur.weekday() < 5 and cur not in present:
            missing.append(cur.isoformat())
        cur += dt.timedelta(days=1)
    return missing


def load_and_clean_excel(
    excel_path: Path,
    commodities_cfg: list[dict[str, Any]],
    target_date: str | None = None,
) -> dict[str, CommoditySeries]:
    """读取用户手工 Excel，按品种清洗排序，计算拼接分位与 Y 轴范围，并做缺日/空值审计。"""
    wb = openpyxl.load_workbook(excel_path, data_only=True)
    result: dict[str, CommoditySeries] = {}

    cutoff = dt.date.fromisoformat(target_date) if target_date else None

    for cfg in commodities_cfg:
        kw = cfg["sheet_keyword"]
        matched_sheet = next((s for s in wb.sheetnames if kw in s), None)
        if not matched_sheet:
            raise ValueError(f"Excel 中未找到包含 '{kw}' 的工作表，现有工作表：{wb.sheetnames}")

        ws = wb[matched_sheet]
        raw_rows = list(ws.iter_rows(values_only=True))
        if len(raw_rows) < 3:
            raise ValueError(f"工作表 {matched_sheet} 数据行数不足")

        near_contract = str(raw_rows[1][1] or "").strip()
        far_contract = str(raw_rows[1][3] or "").strip()

        by_date: dict[dt.date, SpreadPoint] = {}
        null_cells: list[str] = []

        for r in raw_rows[2:]:
            d = _parse_date(r[0])
            if d is None:
                continue
            if cutoff and d > cutoff:
                continue
            ne = _to_float(r[1]) if len(r) > 1 else None
            ni = _to_float(r[2]) if len(r) > 2 else None
            fe = _to_float(r[3]) if len(r) > 3 else None
            fi = _to_float(r[4]) if len(r) > 4 else None

            # 检测单边缺失（例如白银 11/26 出口有值而进口为空）
            if (ne is not None) != (ni is not None):
                null_cells.append(f"{d.isoformat()} 近月单边缺失")
            if (fe is not None) != (fi is not None):
                null_cells.append(f"{d.isoformat()} 远月单边缺失")

            by_date[d] = SpreadPoint(
                date=d.isoformat(),
                near_export=ne,
                near_import=ni,
                far_export=fe,
                far_import=fi,
            )

        sorted_dates = sorted(by_date.keys())
        if not sorted_dates:
            raise ValueError(f"工作表 {matched_sheet} 无有效日期数据")

        points = [by_date[d] for d in sorted_dates]

        # 拼接序列（同日优先远月主力，未切换前取近月）用于经验分位计算，与 12.29 原图 100% 一致
        stitched_imp = [
            p.far_import if p.far_import is not None else p.near_import
            for p in points
        ]
        stitched_imp_valid = [x for x in stitched_imp if x is not None]

        latest_pt = points[-1]
        latest_imp = (
            latest_pt.far_import if latest_pt.far_import is not None else latest_pt.near_import
        )
        latest_exp = (
            latest_pt.far_export if latest_pt.far_export is not None else latest_pt.near_export
        )
        if latest_imp is None or latest_exp is None:
            raise ValueError(f"{cfg['name']} 最新日期 {latest_pt.date} 存在空值")

        prev_imp = None
        prev_exp = None
        if len(points) >= 2:
            prev_pt = points[-2]
            prev_imp = prev_pt.far_import if prev_pt.far_import is not None else prev_pt.near_import
            prev_exp = prev_pt.far_export if prev_pt.far_export is not None else prev_pt.near_export

        pct = round(100 * sum(1 for x in stitched_imp_valid if x <= latest_imp) / len(stitched_imp_valid))

        all_imp = [
            v for p in points for v in (p.near_import, p.far_import) if v is not None
        ]
        all_exp = [
            v for p in points for v in (p.near_export, p.far_export) if v is not None
        ]
        imp_ymin, imp_ymax = _compute_y_bounds(all_imp)
        exp_ymin, exp_ymax = _compute_y_bounds(all_exp)

        result[cfg["key"]] = CommoditySeries(
            key=cfg["key"],
            name=cfg["name"],
            card_title=cfg["card_title"],
            slide_title=cfg["slide_title"],
            short_char=cfg["short_char"],
            code=cfg["code"],
            unit_short=cfg["unit_short"],
            unit_full=cfg["unit_full"],
            decimals=int(cfg["decimals"]),
            y_decimals=int(cfg["y_decimals"]),
            bar_color=cfg["bar_color"],
            badge_bg=cfg["badge_bg"],
            badge_border=cfg["badge_border"],
            badge_text=cfg["badge_text"],
            sheet_name=matched_sheet,
            near_contract=near_contract,
            far_contract=far_contract,
            points=points,
            latest_date=latest_pt.date,
            latest_import=latest_imp,
            latest_export=latest_exp,
            prev_import=prev_imp,
            prev_export=prev_exp,
            import_percentile=pct,
            import_y_min=imp_ymin,
            import_y_max=imp_ymax,
            export_y_min=exp_ymin,
            export_y_max=exp_ymax,
            missing_weekdays=_find_missing_weekdays(sorted_dates),
            null_cells=null_cells,
        )

    return result


def save_cleaned_snapshot(
    series_map: dict[str, CommoditySeries],
    output_path: Path,
) -> Path:
    """将清洗校验后的全量结构化结果存为 JSON 快照（供追溯与后续自动化接入）。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "commodities": {k: asdict(v) for k, v in series_map.items()},
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path
