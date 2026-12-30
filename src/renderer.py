"""Jinja2 HTML 模板组装与 Playwright 无头浏览器 1080×1440 高清 PNG 渲染器。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from playwright.sync_api import sync_playwright

from src.chart_svg import build_dual_track_svg
from src.loader import CommoditySeries


def fmt_signed(val: float, decimals: int = 0) -> str:
    """格式化带正负号与千分位分隔符的价差数值（如 +10,443 / -156 / +6.2）。"""
    rounded = round(val, decimals)
    if rounded == 0:
        rounded = 0.0
    sign = "+" if rounded > 0 else ""
    if decimals == 0:
        return f"{sign}{int(round(rounded)):,}"
    return f"{sign}{rounded:,.{decimals}f}"


def fmt_abs(val: float, decimals: int = 0) -> str:
    rounded = abs(round(val, decimals))
    if decimals == 0:
        return f"{int(round(rounded)):,}"
    return f"{rounded:,.{decimals}f}"


def _resolve_record_tone(rec: dict[str, Any], status: str) -> str:
    """判定单笔复盘记录的配色语义（与第 6 页红涨绿跌统一）。

    返回值：
      - "gain"      : 红色（收敛笔正向回归 / 赚钱）
      - "loss"      : 绿色（收敛笔负向偏离 / 亏钱）
      - "observing" : 黄色（观察中）
      - "empty"     : 灰色（持平 / 无记录）
    """
    explicit = str(rec.get("outcome") or rec.get("tone") or "").strip().lower()
    if explicit in ("gain", "profit", "positive", "red"):
        return "gain"
    if explicit in ("loss", "negative", "green"):
        return "loss"
    if explicit in ("observing", "amber", "yellow"):
        return "observing"
    if explicit in ("empty", "neutral", "flat", "gray"):
        return "empty"

    if status == "observing":
        return "observing"

    conv_pts = rec.get("convergence_points")
    if conv_pts is not None:
        val = float(conv_pts)
        if val > 0:
            return "gain"
        if val < 0:
            return "loss"
        return "empty"

    if status in ("loss", "diverged", "stopped"):
        return "loss"
    return "gain"


def _build_review_context(
    ledger_cfg: dict[str, Any],
    series_map: dict[str, CommoditySeries],
) -> list[dict[str, Any]]:
    """把持久化台账与当日最新价差融合，生成第 5 页分品种卡片数据。"""
    order = ["silver", "copper", "platinum"]
    cards: list[dict[str, Any]] = []
    ledger_commodities = ledger_cfg.get("commodities", {})

    for key in order:
        s = series_map[key]
        lcfg = ledger_commodities.get(key, {})
        raw_records = lcfg.get("records", [])
        formatted_rows: list[dict[str, Any]] = []
        converged_count = 0
        observing_count = 0
        gain_count = 0
        loss_count = 0
        net_convergence = 0.0

        for rec in raw_records:
            dec = int(rec.get("decimals", s.decimals))
            status = rec.get("status", "observing")
            tone = _resolve_record_tone(rec, status)
            unit_str = rec.get("unit", s.unit_short)

            if status == "observing":
                observing_count += 1
            else:
                converged_count += 1
                if tone == "gain":
                    gain_count += 1
                elif tone == "loss":
                    loss_count += 1

            start_str = fmt_signed(float(rec["start_spread"]), dec)
            if rec.get("end_spread") is not None:
                end_str = fmt_signed(float(rec["end_spread"]), dec)
            else:
                end_str = f"现 {fmt_signed(s.latest_import, dec)}"

            if rec.get("convergence_points") is not None:
                conv_val = float(rec["convergence_points"])
                if tone == "loss" and conv_val > 0:
                    conv_val = -abs(conv_val)
                elif tone == "gain" and conv_val < 0:
                    conv_val = abs(conv_val)
                if status != "observing":
                    net_convergence += conv_val
                conv_str = f"{fmt_signed(conv_val, dec)} {unit_str}"
            else:
                # 观察中：展示当前价差相对起始锚点的变化（附单位）
                delta = float(rec["start_spread"]) - s.latest_import
                rounded_delta = round(delta, dec)
                if rounded_delta > 0:
                    conv_str = f"回落 {fmt_abs(delta, dec)} {unit_str}"
                elif rounded_delta < 0:
                    conv_str = f"扩宽 {fmt_abs(delta, dec)} {unit_str}"
                else:
                    conv_str = f"持平 {fmt_abs(0.0, dec)} {unit_str}"

            default_status_label = (
                "观察中"
                if status == "observing"
                else ("已收敛" if status == "converged" else "已结束")
            )

            formatted_rows.append(
                {
                    "contract_pair": rec["contract_pair"],
                    "period": f"{rec['start_label']} → {rec['end_label']}"
                    if status != "observing"
                    else f"{rec['start_label']} 起",
                    "holding_days": rec.get("holding_days", ""),
                    "start_spread": start_str,
                    "end_spread": end_str,
                    "convergence_str": conv_str,
                    "unit": unit_str,
                    "status": status,
                    "tone": tone,
                    "status_label": rec.get("status_label", default_status_label),
                    "summary": rec.get("summary", ""),
                }
            )

        if converged_count > 0:
            pill = f"已收敛 {converged_count} 笔" + (f" · 观察中 {observing_count} 笔" if observing_count else "")
            if net_convergence > 0 or (net_convergence == 0 and gain_count > loss_count):
                pill_tone = "gain"
            elif net_convergence < 0 or (net_convergence == 0 and loss_count > gain_count):
                pill_tone = "loss"
            else:
                pill_tone = "empty"
        elif observing_count > 0:
            pill = f"观察中 {observing_count} 笔"
            pill_tone = "observing"
        else:
            pill = "暂无记录"
            pill_tone = "empty"

        latest_summary = next((r["summary"] for r in reversed(formatted_rows) if r["summary"]), "")

        cards.append(
            {
                "key": key,
                "short_char": s.short_char,
                "code": s.code,
                "name": s.name,
                "bar_color": s.bar_color,
                "display_name": lcfg.get("display_name", f"{s.name} · 进口价差台账"),
                "pill": pill,
                "pill_tone": pill_tone,
                "rows": formatted_rows,
                "summary": latest_summary,
                "empty_hint": lcfg.get("empty_hint", "暂无历史模型回归记录。"),
                "latest_import_str": f"{fmt_signed(s.latest_import, s.decimals)} {s.unit_short}",
                "latest_percentile": s.import_percentile,
            }
        )

    return cards


def render_all_slides(
    templates_dir: Path,
    output_dir: Path,
    daily_cfg: dict[str, Any],
    ledger_cfg: dict[str, Any],
    series_map: dict[str, CommoditySeries],
    device_scale_factor: int = 1,
    keep_html: bool = False,
) -> list[Path]:
    """渲染全套 6 张 1080×1440 PNG 图片及一份一屏预览页 preview.html。"""
    output_dir.mkdir(parents=True, exist_ok=True)
    html_cache_dir = output_dir / "_html"
    if keep_html:
        html_cache_dir.mkdir(parents=True, exist_ok=True)

    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html"]),
    )
    env.filters["fmt_signed"] = fmt_signed

    meta = daily_cfg["meta"]
    overview_cfg = daily_cfg["overview"]
    anchors_cfg = daily_cfg.get("anchors", {})
    notes_cfg = daily_cfg.get("commodity_notes", {})

    # 准备 6 张卡片的模板与上下文
    slide_specs: list[tuple[str, str, dict[str, Any]]] = []

    # Slide 1: 总览
    overview_cards = []
    for key in ("silver", "copper", "platinum"):
        s = series_map[key]
        overview_cards.append(
            {
                "key": key,
                "title": s.card_title,
                "status_pill": overview_cfg["status_pills"][key],
                "bar_color": s.bar_color,
                "percentile": s.import_percentile,
                "import_str": fmt_signed(s.latest_import, s.decimals),
                "export_str": fmt_signed(s.latest_export, s.decimals),
                "unit_short": s.unit_short,
            }
        )

    slide_specs.append(
        (
            "01_概览.png",
            "slide_01_overview.html",
            {
                "meta": meta,
                "stamp": meta["display_date"],
                "stamp_wide": True,
                "section_title": overview_cfg["section_title"],
                "cards": overview_cards,
                "note_lines": overview_cfg["note_lines"],
            },
        )
    )

    # Slides 2–4: 白银 / 铜 / 铂
    for filename, key in (
        ("02_白银.png", "silver"),
        ("03_铜.png", "copper"),
        ("04_铂.png", "platinum"),
    ):
        s = series_map[key]
        c_anchors = anchors_cfg.get(key, [])
        c_note = notes_cfg.get(key, {})
        import_svg = build_dual_track_svg(s, panel="import", anchors=c_anchors)
        export_svg = build_dual_track_svg(s, panel="export", anchors=c_anchors)
        slide_specs.append(
            (
                filename,
                "slide_commodity.html",
                {
                    "meta": meta,
                    "stamp": s.code,
                    "stamp_wide": False,
                    "series": s,
                    "import_value_str": f"{fmt_signed(s.latest_import, s.decimals)} {s.unit_short}",
                    "export_value_str": f"{fmt_signed(s.latest_export, s.decimals)} {s.unit_short}",
                    "import_svg": import_svg,
                    "export_svg": export_svg,
                    "legend": c_note.get("legend", "◆ 历史模型异动锚点"),
                    "note": c_note.get("note", ""),
                },
            )
        )

    # Slide 5: 新增合规分品种复盘页
    review_cfg = daily_cfg["review_page"]
    review_cards = _build_review_context(ledger_cfg, series_map)
    slide_specs.append(
        (
            "05_复盘.png",
            "slide_05_review.html",
            {
                "meta": meta,
                "stamp": review_cfg.get("stamp", "复盘"),
                "stamp_wide": False,
                "review": review_cfg,
                "cards": review_cards,
            },
        )
    )

    # Slide 6: 今天变了什么 + 未来 5 日日历
    marginal_cfg = daily_cfg["marginal"]
    slide_specs.append(
        (
            "06_今天变了什么.png",
            "slide_06_marginal.html",
            {
                "meta": meta,
                "stamp": marginal_cfg.get("stamp", "边际"),
                "stamp_wide": False,
                "marginal": marginal_cfg,
            },
        )
    )

    # 组装全部 HTML 字符串（默认内存渲染，仅 keep_html=True 时落盘供调试）
    render_jobs: list[tuple[str, Path]] = []
    for png_name, tpl_name, ctx in slide_specs:
        html_str = env.get_template(tpl_name).render(**ctx)
        if keep_html:
            html_path = html_cache_dir / f"{Path(png_name).stem}.html"
            html_path.write_text(html_str, encoding="utf-8")
        render_jobs.append((html_str, output_dir / png_name))

    # 使用本地 Chrome（优先）或 Playwright Chromium 截图
    rendered_paths: list[Path] = []
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(headless=True)

        context = browser.new_context(
            viewport={"width": 1080, "height": 1440},
            device_scale_factor=device_scale_factor,
        )
        page = context.new_page()

        for html_str, png_path in render_jobs:
            page.set_content(html_str, wait_until="load")
            page.evaluate("document.fonts && document.fonts.ready")
            page.screenshot(path=str(png_path), full_page=False)
            rendered_paths.append(png_path)

        browser.close()

    # 生成一屏六图总览页 preview.html
    preview_items = "\n".join(
        f'<figure><img src="{p.name}" alt="{p.stem}" /><figcaption>{p.name}</figcaption></figure>'
        for p in rendered_paths
    )
    preview_html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>跨境价差笔记 {meta['issue_no']} ({meta['display_date']}) 六图预览</title>
<style>
  body {{ margin: 0; padding: 28px; background: #1e293b; color: #f8fafc; font-family: 'PingFang SC', sans-serif; }}
  h1 {{ font-size: 22px; margin: 0 0 20px; font-weight: 600; }}
  .grid {{ display: grid; grid-template-columns: repeat(3, minmax(260px, 1fr)); gap: 22px; max-width: 1400px; margin: 0 auto; }}
  figure {{ margin: 0; background: #0f172a; padding: 12px; border-radius: 12px; }}
  img {{ width: 100%; height: auto; border-radius: 6px; display: block; }}
  figcaption {{ margin-top: 10px; font-size: 14px; color: #cbd5e1; text-align: center; }}
</style>
</head>
<body>
<h1>跨境价差笔记 {meta['issue_no']} · {meta['display_date']} 六图预览</h1>
<div class="grid">{preview_items}</div>
</body>
</html>"""
    (output_dir / "preview.html").write_text(preview_html, encoding="utf-8")

    return rendered_paths
