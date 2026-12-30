# CrossBridge · 跨境价差笔记自动化生成系统

面向大宗商品（白银 / 沪铜 / 铂金）跨境价差追踪与公众号/图文日更的轻量化数据清洗与手账风渲染流水线。

## 一、项目架构

```text
CrossBridge/
├── .gitignore
├── README.md
├── requirements.txt
├── run.py                         # 主入口 CLI（fetch-stocks / init-daily / render / pack）
├── config/
│   ├── commodities.yaml           # 三品种元数据、配色、单位、Phase 2 价差公式参数占位
│   └── review_ledger.yaml         # 持久化分品种合规复盘台账（自动累积渲染至第 5 页）
├── data/
│   ├── raw/                       # 原始手工 Excel 底账（每日新增表格放这里）
│   ├── daily/YYYY-MM-DD.yaml      # 每日结构化配置（期号、锚点、笔记、边际仓单与日历）
│   └── cleaned/YYYY-MM-DD.json    # 清洗后的结构化快照（含分位、缺日与空值审计）
├── assets/
│   └── reference/2026-12-29/      # 历史参考视觉稿（12.29 原图归档）
├── src/
│   ├── loader.py                  # Excel 读取、排序去重、单边空值检测、经验分位 & 纵轴计算
│   ├── fetchers/
│   │   ├── stocks.py              # 上期所(SHFE) / 广期所(GFEX) / CME 官方仓单抓取
│   │   └── market_stub.py         # Phase 2 预留：公开行情抓取与历史缺日公式校准补算
│   ├── chart_svg.py               # 纯矢量双轨折线图 SVG 生成器（零轴虚线 + 动态 ◆ 锚点）
│   ├── renderer.py                # Jinja2 + Playwright 1080×1440 高清渲染器（内存渲染不留垃圾）
│   └── post_writer.py             # 证监会合规口径公众号配文草稿生成器
├── templates/                     # 6 页 1:1 手账风 HTML/CSS 模板
└── output/YYYY-MM-DD/             # 纯净交付区（6 张 1080×1440 PNG + preview.html + post_draft.md）
```

## 二、日常使用流程

### 1. 抓取最新交易所官方仓单（SHFE + GFEX + CME）
```bash
python3 run.py fetch-stocks --date 2026-12-30
```

### 2. 新交易日初始化草稿配置
将新一天 Excel 放入 `data/raw/` 后运行（可省略 `--excel`，脚本按日期自动匹配）：
```bash
python3 run.py init-daily --date 2026-12-31 --issue No.004
```
随后按需微调 `data/daily/2026-12-31.yaml` 中的锚点、手写笔记和日历；若某品种完成新的模型回归周期，在 `config/review_ledger.yaml` 对应品种下追加一行记录。

### 3. 一键渲染 6 张高清卡片 + 公众号配文草稿 + 跨平台交付 ZIP
```bash
python3 run.py render --date 2026-12-30
```
输出目录：`output/2026-12-30/`（含纯 ASCII 命名的 `01_overview.png` 至 `06_marginal.png`、`preview.html`、`post_draft.md`），并自动生成跨平台纯净压缩包 `output/2026-12-30.zip`（不含 `__MACOSX/`、`.DS_Store`、`._*`，可直接发给 Windows/macOS 同事，避免文件名乱码）。如需单独重打包可运行 `python3 run.py pack --date 2026-12-30`。

## 三、合规表述设计
- 全套卡片及配文严格遵循证券期货公开传播合规口径：使用「模型异动锚点」「理论收敛」「模拟推演 · 非投资建议」替代「开仓/平仓/盈利/买卖信号」等高风险词汇。
- 第 5 页分品种台账自动附带「未计入税费、滑点及汇率成本，仅作历史模型推演复盘」底部声明。

## 四、Phase 2 优化路线（已预留接口）
- 在 `src/fetchers/market_stub.py` 中接入公开境内外期货行情与离岸/在岸汇率接口；
- 基于 `config/commodities.yaml` 的 `phase2_formula` 与历史手工 Excel 反向校准残差偏移；
- 对手工底账中缺失的交易日自动补算并标注来源（手工录入值始终拥有最高优先级）。
