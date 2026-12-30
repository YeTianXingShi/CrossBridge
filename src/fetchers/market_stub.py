"""Phase 2 扩展占位：公开期货行情拉取、汇率获取与进出口价差公式校准补缺模块。

后续接入方式：
1. 实现 fetch_domestic_futures()（如 AkShare / 新浪 / 东财获取 SHFE AG/CU、GFEX PT 指定合约日线）
2. 实现 fetch_overseas_futures()（如 COMEX SI/HG、NYMEX PL 及 USDCNH 汇率）
3. 根据 config/commodities.yaml 中的 phase2_formula 参数，并用手工 Excel 历史行反推校准残差偏移量
4. 仅对 Excel 中缺失的交易日或最新未录日期进行补全，手工已录值始终保持最高优先级。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class CalibratedFormula:
    commodity_key: str
    vat_rate: float
    unit_multiplier: float
    import_offset: float
    export_offset: float
    mae_against_manual: float


def compute_spreads(
    domestic_price: float,
    overseas_price: float,
    fx_rate: float,
    unit_multiplier: float,
    vat_rate: float = 0.13,
    import_offset: float = 0.0,
    export_offset: float = 0.0,
) -> tuple[float, float]:
    """标准跨境进出口价差公式占位（返回: (import_spread, export_spread)）。"""
    overseas_cny_ex_vat = overseas_price * fx_rate * unit_multiplier
    overseas_cny_inc_vat = overseas_cny_ex_vat * (1.0 + vat_rate)
    import_spread = domestic_price - overseas_cny_inc_vat - import_offset
    export_spread = domestic_price - overseas_cny_ex_vat - export_offset
    return (round(import_spread, 4), round(export_spread, 4))


def backfill_missing_dates(*_args: Any, **_kwargs: Any) -> None:
    raise NotImplementedError("Phase 2 优化项：公开行情自动拉取与历史缺日补算接口尚未启用。")
