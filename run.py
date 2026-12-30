#!/usr/bin/env python3
"""CrossBridge 主入口 CLI。

常用命令：
    python3 run.py render --date 2026-12-30       # 清洗 Excel + 生成 6 张高清图 + 配文草稿 + 跨平台纯净 ZIP
    python3 run.py pack --date 2026-12-30         # 单独重新打包 Windows/macOS 通用纯净 ZIP（不含 __MACOSX）
    python3 run.py fetch-stocks --date 2026-12-30 # 实时抓取上期所/广期所/CME 最新仓单数据
    python3 run.py init-daily --date 2026-12-31 --issue No.004 --excel data/raw/白银、铜、铂_境内外日线价差12.31.xlsx
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from src.fetchers.stocks import fetch_latest_exchange_stocks
from src.loader import load_and_clean_excel, save_cleaned_snapshot
from src.post_writer import generate_post_draft
from src.renderer import fmt_signed, pack_delivery_zip, render_all_slides

ROOT = Path(__file__).resolve().parent


def _load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def cmd_fetch_stocks(args: argparse.Namespace) -> None:
    data = fetch_latest_exchange_stocks(args.date)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _resolve_excel_path(date_str: str, explicit_excel: str | None) -> str:
    """若未显式传入 --excel，则自动在 data/raw/ 中按 M.D 后缀匹配对应日期的 Excel。"""
    if explicit_excel:
        return explicit_excel
    _, m, d = date_str.split("-")
    tag = f"{int(m)}.{int(d)}"
    raw_dir = ROOT / "data/raw"
    matches = sorted(p for p in raw_dir.glob("*.xlsx") if tag in p.name)
    if not matches:
        raise SystemExit(f"未在 data/raw/ 中找到包含 '{tag}' 的 Excel 文件，请显式传入 --excel。")
    return str(matches[-1].relative_to(ROOT))


def cmd_init_daily(args: argparse.Namespace) -> None:
    commodities_cfg = _load_yaml(ROOT / "config/commodities.yaml")["commodities"]
    excel_rel = _resolve_excel_path(args.date, args.excel)
    excel_path = ROOT / excel_rel
    series_map = load_and_clean_excel(excel_path, commodities_cfg, target_date=args.date)
    stocks = fetch_latest_exchange_stocks(args.date)

    out_yaml = ROOT / "data/daily" / f"{args.date}.yaml"
    if out_yaml.exists() and not args.force:
        raise SystemExit(f"配置文件已存在：{out_yaml}（如需覆盖请加 --force）")

    display_date = args.date.replace("-", ".")
    ag, cu, pt = series_map["silver"], series_map["copper"], series_map["platinum"]

    # 自动拼装最新仓单草稿片段
    shfe = stocks.get("shfe") or {}
    gfex_pt = stocks.get("gfex_pt") or {}
    ag_shfe = shfe.get("silver")
    cu_shfe = shfe.get("copper")

    def _stock_seg(label_prefix: str, val_str: str, chg: float, unit: str) -> list[dict]:
        tone = "up" if chg > 0 else "down"
        chg_str = f"+{chg:.1f}" if chg > 0 else f"{chg:.1f}"
        return [
            {"text": label_prefix, "tone": "normal"},
            {"text": val_str, "tone": tone},
            {"text": f" {unit}（日 ", "tone": "normal"},
            {"text": chg_str, "tone": tone},
            {"text": f" {unit}）；外盘仓单待补充核对。", "tone": "normal"},
        ]

    draft = {
        "meta": {
            "issue_no": args.issue,
            "date": args.date,
            "display_date": display_date,
            "window_label": "近3个月",
            "trading_days_label": f"近 3 个月（{len(cu.points)} 实录交易日）",
            "excel_file": excel_rel,
            "compliance_ribbon": "模拟推演 · 非投资建议",
        },
        "overview": {
            "section_title": "今日三品种进出口窗口速览",
            "note_lines": [
                f"↑ {display_date} 最新价差已更新，右滑查看双轨走势与分品种复盘。"
            ],
            "status_pills": {
                "silver": "无套利区间 · 暂无锚点",
                "copper": "区间跟踪 · 留存历史 ◆",
                "platinum": "高位震荡 · 留存 ◆ 锚点",
            },
        },
        "anchors": {"silver": [], "copper": [], "platinum": []},
        "commodity_notes": {
            "silver": {
                "legend": "◆ 历史模型异动锚点",
                "note": f"笔记：白银进口价差报 {fmt_signed(ag.latest_import, ag.decimals)} {ag.unit_short}（分位 {ag.import_percentile}%）。",
            },
            "copper": {
                "legend": "◆ 历史模型异动锚点",
                "note": f"笔记：沪铜进口价差报 {fmt_signed(cu.latest_import, cu.decimals)} {cu.unit_short}（分位 {cu.import_percentile}%）。",
            },
            "platinum": {
                "legend": "◆ 历史模型异动锚点",
                "note": f"笔记：铂金进口价差报 {fmt_signed(pt.latest_import, pt.decimals)} {pt.unit_short}（分位 {pt.import_percentile}%）。",
            },
        },
        "review_page": {
            "title": "模型价差回归复盘",
            "subtitle": "分品种历史锚点跟踪 · 模拟口径（不含税费与滑点）",
            "stamp": "复盘",
            "section_title": "分品种模拟回归与观察台账",
            "note": "笔记：各品种历史模型锚点回归周期均按品种沉淀归档于本页。",
            "disclaimer": "※ 本页仅基于公开价差数据做历史模型推演复盘，未计入税费、滑点及汇率成本，不构成任何投资或交易建议。",
        },
        "marginal": {
            "title": "今天变了什么",
            "subtitle": "只写三品种边际变化，不重复品种介绍",
            "stamp": "边际",
            "data_as_of": f"{shfe.get('date', args.date)} 官方仓单",
            "items": [
                {
                    "badge": "银",
                    "segments": _stock_seg("上期所仓单报 ", f"{round(ag_shfe['total_ton']):,}", ag_shfe["change_ton"], "吨")
                    if ag_shfe
                    else [{"text": "待补充上期所与 COMEX 白银仓单变化。", "tone": "normal"}],
                },
                {
                    "badge": "铜",
                    "segments": _stock_seg("上期所仓单报 ", f"{round(cu_shfe['total_ton']):,}", cu_shfe["change_ton"], "吨")
                    if cu_shfe
                    else [{"text": "待补充上期所与 LME 铜库存变化。", "tone": "normal"}],
                },
                {
                    "badge": "铂",
                    "segments": _stock_seg("广期所仓单报 ", f"{round(gfex_pt['total_kg']):,}", gfex_pt["change_kg"], "千克")
                    if gfex_pt
                    else [{"text": "待补充广期所与 NYMEX 铂仓单变化。", "tone": "normal"}],
                },
            ],
            "calendar_title": "未来 5 日跨境交易关注日历",
            "calendar": [{"date": "待补", "text": "请补充未来 5 日境内外休市与关键事件"}],
        },
    }

    out_yaml.parent.mkdir(parents=True, exist_ok=True)
    out_yaml.write_text(yaml.safe_dump(draft, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"已生成每日配置草稿：{out_yaml}")


def cmd_render(args: argparse.Namespace) -> None:
    commodities_cfg = _load_yaml(ROOT / "config/commodities.yaml")["commodities"]
    ledger_cfg = _load_yaml(ROOT / "config/review_ledger.yaml")
    daily_path = ROOT / "data/daily" / f"{args.date}.yaml"
    if not daily_path.exists():
        raise SystemExit(f"未找到每日配置文件：{daily_path}，可先运行 init-daily 生成草稿。")
    daily_cfg = _load_yaml(daily_path)

    excel_rel = args.excel or daily_cfg["meta"]["excel_file"]
    excel_path = ROOT / excel_rel
    series_map = load_and_clean_excel(excel_path, commodities_cfg, target_date=args.date)

    # 1. 保存清洗快照（JSON，不生成多余 Excel）
    snapshot_path = save_cleaned_snapshot(
        series_map, ROOT / "data/cleaned" / f"{args.date}.json"
    )
    print(f"[1/4] 数据清洗完成 -> {snapshot_path}")
    for key in ("silver", "copper", "platinum"):
        s = series_map[key]
        print(
            f"      {s.name}: 最新={s.latest_date} | 进口={fmt_signed(s.latest_import, s.decimals)} "
            f"| 出口={fmt_signed(s.latest_export, s.decimals)} {s.unit_short} | 进口分位={s.import_percentile}% "
            f"| 实录={len(s.points)}日 | 缺席工作日={len(s.missing_weekdays)}日"
        )

    # 2. 渲染 6 张 1080×1440 高清 PNG + preview.html
    output_dir = ROOT / "output" / args.date
    png_paths = render_all_slides(
        templates_dir=ROOT / "templates",
        output_dir=output_dir,
        daily_cfg=daily_cfg,
        ledger_cfg=ledger_cfg,
        series_map=series_map,
        device_scale_factor=args.scale,
        keep_html=args.keep_html,
    )
    print(f"[2/4] 效果图渲染完成（共 {len(png_paths)} 张）-> {output_dir}")
    for p in png_paths:
        print(f"      - {p.name}")

    # 3. 生成公众号图文配文草稿
    post_path = generate_post_draft(
        output_path=output_dir / "post_draft.md",
        daily_cfg=daily_cfg,
        ledger_cfg=ledger_cfg,
        series_map=series_map,
    )
    print(f"[3/4] 公众号配文草稿已生成 -> {post_path}")

    # 4. 生成 Windows / macOS 跨平台纯净 ZIP（无 __MACOSX / .DS_Store / 文件名乱码）
    delivery_files = [*png_paths, output_dir / "preview.html", post_path]
    zip_path = pack_delivery_zip(output_dir, include_files=delivery_files)
    print(f"[4/4] 跨平台交付 ZIP 已生成 -> {zip_path}（可直接发给 Windows/macOS 同事）")


def cmd_pack(args: argparse.Namespace) -> None:
    output_dir = ROOT / "output" / args.date
    if not output_dir.is_dir():
        raise SystemExit(f"未找到输出目录：{output_dir}，请先执行 render。")
    zip_path = pack_delivery_zip(output_dir, zip_path=Path(args.out) if args.out else None)
    print(f"跨平台交付 ZIP 已生成 -> {zip_path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CrossBridge 跨境价差图文生成流水线")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch-stocks", help="实时抓取上期所/广期所/CME 官方仓单")
    p_fetch.add_argument("--date", default=None, help="基准日期 YYYY-MM-DD（默认今天）")
    p_fetch.set_defaults(func=cmd_fetch_stocks)

    p_init = sub.add_parser("init-daily", help="根据新日期 Excel 与官方仓单生成每日配置草稿")
    p_init.add_argument("--date", required=True, help="目标日期 YYYY-MM-DD")
    p_init.add_argument("--issue", required=True, help="期号，例如 No.004")
    p_init.add_argument("--excel", default=None, help="可选：Excel 相对路径（省略时自动从 data/raw/ 匹配）")
    p_init.add_argument("--force", action="store_true", help="覆盖已存在的每日配置")
    p_init.set_defaults(func=cmd_init_daily)

    p_render = sub.add_parser("render", help="清洗数据并渲染 6 张高清卡片 + 公众号配文草稿 + 跨平台 ZIP")
    p_render.add_argument("--date", required=True, help="目标日期 YYYY-MM-DD")
    p_render.add_argument("--excel", default=None, help="可选：覆盖配置中的 Excel 路径")
    p_render.add_argument("--scale", type=int, default=1, help="渲染倍率（默认 1 输出标准 1080×1440；设 2 可输出 2160×2880）")
    p_render.add_argument("--keep-html", action="store_true", help="调试用：将中间 HTML 保存到 output/<date>/_html/")
    p_render.set_defaults(func=cmd_render)

    p_pack = sub.add_parser("pack", help="将指定日期的 output 目录打包为 Windows/macOS 通用纯净 ZIP")
    p_pack.add_argument("--date", required=True, help="目标日期 YYYY-MM-DD")
    p_pack.add_argument("--out", default=None, help="可选：自定义输出 ZIP 路径（默认 output/<date>.zip）")
    p_pack.set_defaults(func=cmd_pack)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
