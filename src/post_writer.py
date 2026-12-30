"""公众号图文配文草稿生成器（严格遵循证监会合规表述口径）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.loader import CommoditySeries
from src.renderer import fmt_signed


def generate_post_draft(
    output_path: Path,
    daily_cfg: dict[str, Any],
    ledger_cfg: dict[str, Any],
    series_map: dict[str, CommoditySeries],
) -> Path:
    meta = daily_cfg["meta"]
    ag = series_map["silver"]
    cu = series_map["copper"]
    pt = series_map["platinum"]

    cu_recs = ledger_cfg.get("commodities", {}).get("copper", {}).get("records", [])
    latest_cu_rec = cu_recs[0] if cu_recs else None

    marginal_lines = []
    for item in daily_cfg["marginal"]["items"]:
        text = "".join(seg["text"] for seg in item["segments"])
        marginal_lines.append(f"- **{item['badge']}**：{text}")

    calendar_lines = [
        f"- **{c['date']}**：{c['text']}" for c in daily_cfg["marginal"]["calendar"]
    ]

    review_block = ""
    if latest_cu_rec:
        conv_pts = fmt_signed(float(latest_cu_rec["convergence_points"]), int(latest_cu_rec.get("decimals", 0)))
        start_s = fmt_signed(float(latest_cu_rec["start_spread"]), int(latest_cu_rec.get("decimals", 0)))
        end_s = fmt_signed(float(latest_cu_rec["end_spread"]), int(latest_cu_rec.get("decimals", 0)))
        review_block = (
            f"### 本期模型复盘亮点（详见图 5）\n"
            f"- **白银（{ag.far_contract}）**：当前进口价差 `{fmt_signed(ag.latest_import, ag.decimals)} {ag.unit_short}`，继续维持无套利观察期（暂无记录）。\n"
            f"- **沪铜（{latest_cu_rec['contract_pair']}）**：`{latest_cu_rec['start_label']}` 进口价差触及 `{start_s} {latest_cu_rec['unit']}` 模型锚点，"
            f"`{latest_cu_rec['end_label']}` 回落至 `{end_s} {latest_cu_rec['unit']}`，单日完成约 **{conv_pts} {latest_cu_rec['unit']}** 理论回归；"
            f"今日（{meta['display_date']}）小幅回弹至 `{fmt_signed(cu.latest_import, cu.decimals)} {cu.unit_short}`。\n"
            f"- **铂金（{pt.far_contract}）**：`12.28` 高位锚点续留观察中，今日进口价差回升至 `{fmt_signed(pt.latest_import, pt.decimals)} {pt.unit_short}`（近 3 月分位 `{pt.import_percentile}%`）。\n"
        )

    md = f"""# 跨境价差笔记 {meta['issue_no']}（{meta['display_date']}）｜沪铜回归复盘沉淀，铂金高位续留观察

> 配图顺序建议：`01_overview.png`（概览）→ `02_silver.png`（白银）→ `03_copper.png`（铜）→ `04_platinum.png`（铂）→ `05_review.png`（复盘）→ `06_marginal.png`（今天变了什么）

---

### 今日三品种进出口窗口速览
- **白银（{ag.far_contract}）**：进口 `{fmt_signed(ag.latest_import, ag.decimals)}` ｜ 出口 `{fmt_signed(ag.latest_export, ag.decimals)} {ag.unit_short}` ｜ 进口分位 **{ag.import_percentile}%**
- **沪铜（{cu.far_contract}）**：进口 `{fmt_signed(cu.latest_import, cu.decimals)}` ｜ 出口 `{fmt_signed(cu.latest_export, cu.decimals)} {cu.unit_short}` ｜ 进口分位 **{cu.import_percentile}%**
- **铂金（{pt.far_contract}）**：进口 `{fmt_signed(pt.latest_import, pt.decimals)}` ｜ 出口 `{fmt_signed(pt.latest_export, pt.decimals)} {pt.unit_short}` ｜ 进口分位 **{pt.import_percentile}%**

{review_block}
### 今天变了什么（仓单与库存边际）
{chr(10).join(marginal_lines)}

### 未来 5 日跨境交易关注日历
{chr(10).join(calendar_lines)}

---

**免责声明**：本文及配图所有数据与图表均基于公开期货行情及仓单信息进行的**历史价差模型模拟推演与研究复盘**，未计入交易手续费、税费、滑点及汇率波动等实盘成本，不构成任何期货、证券或衍生品的投资建议或交易指导。市场有风险，决策请独立审慎。

`#跨境价差` `#内外盘比价` `#沪铜` `#白银` `#铂金` `#大宗商品研究`
"""
    output_path.write_text(md, encoding="utf-8")
    return output_path
