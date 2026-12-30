"""纯矢量 SVG 双轨折线图生成器（1:1 复刻手账双轨价差图与动态锚点标注）。"""

from __future__ import annotations

from html import escape
from typing import Any

from src.loader import CommoditySeries


def _fmt_y_tick(val: float, decimals: int) -> str:
    if decimals == 0:
        return f"{round(val)}"
    return f"{val:.{decimals}f}"


def build_dual_track_svg(
    series: CommoditySeries,
    panel: str,  # "import" | "export"
    anchors: list[dict[str, Any]] | None = None,
    width: int = 846,
    height: int = 310,
) -> str:
    """生成单个价差窗口（进口或出口）的内联 SVG 字符串。"""
    anchors = anchors or []
    points = series.points
    n = len(points)
    if n < 2:
        return ""

    if panel == "import":
        y_min, y_max = series.import_y_min, series.import_y_max
        far_color = "#DC2626"
        near_vals = [p.near_import for p in points]
        far_vals = [p.far_import for p in points]
    else:
        y_min, y_max = series.export_y_min, series.export_y_max
        far_color = "#0D9488"
        near_vals = [p.near_export for p in points]
        far_vals = [p.far_export for p in points]

    near_color = "#475569"

    # 绘图坐标区：左侧留给 Y 轴刻度，右侧留给末端锚点标签不截断
    pad_left = 104.0
    pad_right = 24.0
    pad_top = 26.0
    pad_bottom = 26.0
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom

    def x_of(idx: int) -> float:
        return pad_left + (idx / (n - 1)) * plot_w

    def y_of(val: float) -> float:
        ratio = (val - y_min) / (y_max - y_min)
        return pad_top + (1.0 - ratio) * plot_h

    svg_parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" height="{height}" style="display:block;overflow:visible;">'
    ]

    # 1. 背景浅横参考线（4 等分）
    for step in range(5):
        gy = pad_top + (step / 4.0) * plot_h
        svg_parts.append(
            f'<line x1="{pad_left:.1f}" y1="{gy:.1f}" x2="{width - pad_right:.1f}" y2="{gy:.1f}" '
            f'stroke="#F0ECE2" stroke-width="1.5" />'
        )

    # 2. Y 轴极值刻度文字
    y_dec = series.y_decimals if panel == "import" else 0
    svg_parts.append(
        f'<text x="4" y="{pad_top + 7:.1f}" fill="#64748B" font-size="21" font-weight="500" '
        f'font-family="PingFang SC, Hiragino Sans GB, sans-serif">{_fmt_y_tick(y_max, y_dec)}</text>'
    )
    svg_parts.append(
        f'<text x="4" y="{pad_top + plot_h + 4:.1f}" fill="#64748B" font-size="21" font-weight="500" '
        f'font-family="PingFang SC, Hiragino Sans GB, sans-serif">{_fmt_y_tick(y_min, y_dec)}</text>'
    )

    # 3. 零轴虚线（仅当 0 在区间内时绘制，匹配原图进口面板）
    if y_min < 0 < y_max:
        y0 = y_of(0.0)
        svg_parts.append(
            f'<line x1="{pad_left:.1f}" y1="{y0:.1f}" x2="{width - pad_right:.1f}" y2="{y0:.1f}" '
            f'stroke="#94A3B8" stroke-width="2.4" stroke-dasharray="8 6" />'
        )
        svg_parts.append(
            f'<text x="4" y="{y0 + 7:.1f}" fill="#1E293B" font-size="22" font-weight="700" '
            f'font-family="PingFang SC, Hiragino Sans GB, sans-serif">0</text>'
        )

    # 4. 收集近月与远月有效坐标点（跳过单日空值，保持连续折线与原图一致）
    near_coords = [(i, x_of(i), y_of(v), v) for i, v in enumerate(near_vals) if v is not None]
    far_coords = [(i, x_of(i), y_of(v), v) for i, v in enumerate(far_vals) if v is not None]

    if near_coords:
        pts_str = " ".join(f"{x:.1f},{y:.1f}" for _, x, y, _ in near_coords)
        svg_parts.append(
            f'<polyline fill="none" stroke="{near_color}" stroke-width="3.6" '
            f'stroke-linejoin="round" stroke-linecap="round" points="{pts_str}" />'
        )

    if far_coords:
        pts_str = " ".join(f"{x:.1f},{y:.1f}" for _, x, y, _ in far_coords)
        svg_parts.append(
            f'<polyline fill="none" stroke="{far_color}" stroke-width="4.2" '
            f'stroke-linejoin="round" stroke-linecap="round" points="{pts_str}" />'
        )

    # 5. 智能定位双轨合约内联标签（带白色描边防遮挡，参考原图视觉位置）
    def _label_text(x: float, y: float, text: str, color: str, anchor: str = "middle") -> str:
        # 边界钳制，避免文字超出画布左右边界
        clamped_x = max(pad_left + 75, min(width - pad_right - 75, x))
        clamped_y = max(pad_top + 20, min(pad_top + plot_h - 8, y))
        return (
            f'<text x="{clamped_x:.1f}" y="{clamped_y:.1f}" text-anchor="{anchor}" '
            f'fill="{color}" font-size="22" font-weight="700" '
            f'paint-order="stroke" stroke="#FFFFFF" stroke-width="7" stroke-linejoin="round" '
            f'font-family="PingFang SC, Hiragino Sans GB, sans-serif">{escape(text)}</text>'
        )

    if near_coords:
        # 选取近月中段靠前位置，按品种和面板自动避开曲线波峰/波谷
        mid = near_coords[len(near_coords) // 2]
        avg_near_y = sum(c[2] for c in near_coords) / len(near_coords)
        if series.key == "copper":
            # 沪铜近月在上方留白充足，放曲线上方（复刻 88.png）
            lbl_x = near_coords[int(len(near_coords) * 0.55)][1]
            lbl_y = min(c[2] for c in near_coords[int(len(near_coords) * 0.25) : int(len(near_coords) * 0.72)]) - 16
        elif series.key == "platinum" and panel == "import":
            lbl_x = near_coords[int(len(near_coords) * 0.45)][1]
            lbl_y = min(c[2] for c in near_coords[: int(len(near_coords) * 0.7)]) - 18
        elif series.key == "platinum" and panel == "export":
            lbl_x = near_coords[int(len(near_coords) * 0.45)][1]
            lbl_y = max(c[2] for c in near_coords[: int(len(near_coords) * 0.65)]) + 26
        else:
            # 白银近月放在曲线左下空白处，避免与下降折线相交
            lbl_x = near_coords[int(len(near_coords) * 0.30)][1]
            lbl_y = avg_near_y + 34
        svg_parts.append(_label_text(lbl_x, lbl_y, series.near_contract, near_color))

    if far_coords:
        # 远月标签放在远月段后半区域下方或上方（避开右端锚点）
        anchor_dates = {a["date"] for a in anchors if a.get("panel", "import") == panel}
        has_right_anchor = bool(anchor_dates)
        if series.key == "platinum" and panel == "import":
            lbl_x = far_coords[0][1] - 66
            lbl_y = max(c[2] for c in far_coords) - 8
        elif series.key == "platinum" and panel == "export":
            lbl_x = far_coords[len(far_coords) // 2][1]
            lbl_y = min(c[2] for c in far_coords) - 18
        elif series.key == "copper" and panel == "import":
            lbl_x = far_coords[int(len(far_coords) * 0.56)][1]
            lbl_y = max(c[2] for c in far_coords) + 32
        elif series.key == "silver" and panel == "export":
            lbl_x = far_coords[int(len(far_coords) * 0.65)][1]
            lbl_y = min(c[2] for c in far_coords) - 18
        else:
            idx_pick = int(len(far_coords) * (0.58 if has_right_anchor else 0.68))
            lbl_x = far_coords[idx_pick][1]
            lbl_y = max(c[2] for c in far_coords[max(0, idx_pick - 5) :]) + 30
        svg_parts.append(_label_text(lbl_x, lbl_y, series.far_contract, far_color))

    # 6. 绘制蓝色菱形异动锚点 ◆ 及日期标注（防溢出 & 避让）
    date_to_idx = {p.date: i for i, p in enumerate(points)}
    for anc in anchors:
        if anc.get("panel", "import") != panel:
            continue
        adate = anc["date"]
        if adate not in date_to_idx:
            continue
        idx = date_to_idx[adate]
        val = far_vals[idx] if anc.get("series", "far") == "far" else near_vals[idx]
        if val is None:
            continue
        ax = x_of(idx)
        ay = y_of(val)
        r = 10.5
        diamond_pts = f"{ax:.1f},{ay - r:.1f} {ax + r:.1f},{ay:.1f} {ax:.1f},{ay + r:.1f} {ax - r:.1f},{ay:.1f}"
        svg_parts.append(
            f'<polygon points="{diamond_pts}" fill="#0F3D91" stroke="#FFFFFF" stroke-width="2.6" />'
        )

        pos = anc.get("label_pos", "top")
        label = anc.get("label", adate[5:].replace("-", "."))
        ly = ay - 20 if pos == "top" else ay + 34
        # 靠右边缘时右对齐或略左移，确保日期文字绝不截断
        if ax > width - pad_right - 45:
            lx = min(ax + 4, width - pad_right + 2)
            t_anchor = "end"
        else:
            lx = ax
            t_anchor = "middle"
        svg_parts.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{t_anchor}" '
            f'fill="#0F3D91" font-size="21" font-weight="800" '
            f'paint-order="stroke" stroke="#FFFFFF" stroke-width="6" stroke-linejoin="round" '
            f'font-family="PingFang SC, Hiragino Sans GB, sans-serif">{escape(label)}</text>'
        )

    svg_parts.append("</svg>")
    return "\n".join(svg_parts)
