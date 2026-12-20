# AGENTS.md（项目宪法）

## 项目定位与核心技术栈

- **定位**：宽基 ETF 资金实时监控看板（复刻「国家队 ETF 动向监控」6 大模块），零服务器成本：GitHub Actions 定时抓取 → 静态 JSON → GitHub Pages 前端。
- **前端**：Vite 5 + React 18 + TypeScript（strict）+ Tailwind CSS v3 + ECharts 5 + lucide-react；`base: './'`；红涨绿跌。
- **后端/脚本**：Python 3.11 + requests（唯一第三方依赖）；无数据库、无常驻服务。
- **数据源**：同花顺金融数据开放 API（`https://fuyao.aicubes.cn`，`X-api-key`）。
- **托管**：GitHub Actions（`update-data.yml` / `deploy-pages.yml`）+ GitHub Pages + `data` 孤儿分支。

## 常用命令

| 用途 | 命令 |
|---|---|
| 安装依赖 | `npm install` |
| 生成 Mock 数据 | `npm run mock`（= `python scripts/gen_mock.py` + `python scripts/gen_longhu_mock.py`） |
| 本地开发 / 构建 / 预览 | `npm run dev` / `npm run build`（含 `tsc --noEmit`）/ `npm run preview` |
| API 探测（代码/名称/接口） | `python scripts/probe_api.py` |
| 真实抓取（本地联调） | `python scripts/fetch_etf.py --data-dir .local-data --force`（`--dry-run` 不落盘） |
| 龙虎榜抓取（本地回补） | `python scripts/fetch_longhu.py --data-dir .local-data --date 2026-12-18`（`--force` / `--dry-run` 同 ETF）；历史走势/明细回补加 `--backfill-history 10 --backfill-detail 1`；席位抽样数量 `--seat-detail-top 20`（0 关闭） |
| 单元测试 | `python -m unittest discover -s scripts/tests -v`（68 用例） |
| 部署 | 推送 `main` 自动触发 `deploy-pages.yml`；Actions 手动触发 `update-data`（`force=true` 可非交易时段测试） |

## 目录结构职责说明

- `src/components/`：6 大模块与基础组件（`RadarGauge`、`SummaryCards`、`BroadIndexDonut`、`VolumeSurgeChart`、`EtfRankingTable`、`GroupCards`、`Sparkline`、`SurgeBadge`、`HeaderBar`、`ReactECharts`）。
- `src/services/dataSource.ts`：唯一数据入口（远端 `data` 分支 → 回退 `public/data/latest.json`）；`src/types/etf.ts` 为 `latest.json` schema v1 契约；`src/hooks/useLatestData.ts` 60s 轮询；`src/utils/format.ts`（格式化/红涨绿跌）、`src/utils/theme.ts`（图表配色与阈值）。
- `scripts/etf_universe.py`：**唯一调参入口**（25 只 ETF × 9 分组、爆量阈值、时段系数、雷达权重、评级区间、估算模型参数）。
- `scripts/calc_indicators.py`：无 IO 纯函数指标；`scripts/ths_client.py`：API 客户端（超时/429 退避/信封解析）；`scripts/fetch_etf.py`：抓取编排 + 缓存 + 输出；`scripts/probe_api.py`：探测；`scripts/gen_mock.py`：Mock 生成；`scripts/tests/`：unittest。
- **龙虎榜模块（`/longhu/`）**：`public/longhu/index.html`（自包含静态页，Vite 原样复制到 `dist/longhu/`）+ `public/longhu/mock.json` + `public/longhu/mock-history.json`；`scripts/calc_longhu.py`（去重/汇总/封板质量/博弈标签/席位标签/连板天梯/情绪/历史纯函数）、`scripts/fetch_longhu.py`（盘后抓取 + 涨跌停池 + 连板天梯 + Top N 席位抽样 + 历史回补/归档）、`scripts/gen_longhu_mock.py`（Mock）；`scripts/tests/test_longhu.py`。页面含一句话复盘、近 10 日走势、交易日切换、情绪条、连板天梯（近 30 日）、封板质量、博弈标签、Top N 买卖前五席位与营业部标签/北向现身、席位概念聚集、搜索/筛选、「排除可转债」「仅北向现身」开关。
- `.github/workflows/update-data.yml`：交易时段每 5 分钟抓取并更新 `data` 分支；`.github/workflows/update-longhu.yml`：交易日盘后 16:00 / 17:30 / 19:00 抓取龙虎榜（与 update-data 共用 `concurrency: group: update-data`）；`deploy-pages.yml`：构建并发布 Pages。
- 线上 `data` 分支（单 commit）：`latest.json` / `history.json` / `trading_days.json` / `intraday/<date>.json` / `fetch_status.json` / `longhu.json` / `longhu_history.json` / `longhu/<date>.json`（保留最近 5 个交易日明细）/ `longhu_status.json`。
- 项目记忆文档：`doc/memory.md`（踩坑记录、可复用方案、架构决策）；`doc/` 下的隐私目录（如 `doc/隐私/`、`doc/private/`）已在 `.gitignore`，不得上传。

## 架构与编码规范

- **数据流单向**：`fetch_etf.py` 写 `latest.json` → 前端只读 JSON；前端禁止直连第三方行情源。
- **口径一致**：改指标只看 `etf_universe.py`；前端 `src/utils/theme.ts` 的 `SURGE_THRESHOLDS` 必须与后端阈值同步；`calc_indicators.py` 保持纯函数并补单测。
- **接口边界**：同花顺分时/高频与 ETF 申购净流入仅同花顺 AI 客户端开放 → 分时靠自身每 5 分钟采样累积（`intraday/<date>.json`），预估净申购为 `heuristic-v1` 估算，UI 必须标注“估算/非官方”。
- **交易日判定**：以交易日历为准；休市日 `--force` 调试取最近交易日，并排除 `date >= trade_date` 的历史 bar。
- **龙虎榜口径**：`calc_longhu.py` 按 `ticker` 去重并保留最小 `range_days`（真实数据有 1/3/10 日榜）、`thscode` 可为 null（可转债保留，`isBond` 按 11/12 开头判定）；金额存原始元、比例存小数；16:00/17:30 早轮 `stock_count < 20` 不覆盖旧快照、19:00 最终写入；盘后抓当日必须显式传 `date`（接口省略 date 会取上一交易日）。涨跌停/炸板池需 `date_ms`（上海零点毫秒，单页上限 200 自动翻页）；情绪条优先用 `limit-up-statistics`，缺失时由三池数量兜底；`gameTag` 由机构/游资净额符号生成；`summaryExBond`/席位的 `buyingExBond`、`stockCountExBond` 由 rows 精确计算（席位 `buying` = rows 的 `hot_money_item_net_value` 之和）。开放 API 不提供「交易所上榜类型」「流通市值」「全量换手率」，前端不得伪造；`dragon-tiger-stock-institution` 只对全部榜 |净额| Top N（默认 20，`--seat-detail-top` 可调，排除可转债）逐只抓取，无单席位金额、多 range 取最小 `range_days`；营业部标签按名称启发式（北向/机构/拉萨系/营业部）；北向仅表示买卖前五席位含深股通/沪股通专用（Top N 抽样），不是全市场北向净流入，UI 必须标注“Top N 抽样”；`limit-up-ladder` 无入参返回近 30 日，仅压缩存每日统计+当日梯队；正常 cron 每轮约 28 个请求（3 榜+3 池+1 统计+1 天梯+Top N 席位），`--backfill-*` 只在显式调用时发请求。
- **改完必验**：`npm run build`（零 TS 报错）+ `python -m unittest discover -s scripts/tests -v` + 必要时截图/真实数据验证；**测试不通过不得声称完成**。
- 单次文件写入较大时拆块；中文文档、英文标识符。

## 安全红线与禁区

- **禁止入库**：`.env`、`push_git.bat`、`.local-data/`、`data-branch/`、`参考界面/`、`doc/隐私/`、`doc/private/`、`scripts/probe_report.json`（均已在 `.gitignore`；提交前用 `git check-ignore` / `git status` 核对）。
- **密钥**：`THS_API_KEY` 只存本机 `.env` 与 GitHub Secrets；文档/代码/记忆只写变量名不写明文；禁止写入前端代码或日志。
- **不要随意改**：`.github/workflows/*`（cron 与 `data` 分支 amend+force 逻辑）、`data` 分支结构、`latest.json` 字段名（前后端契约）；改动需同步 `src/types/etf.ts` 与脚本并回归。
- 公开仓库只放公开行情指标，禁止放个人持仓/隐私数据。
- 遵循全局 `~/.codex/AGENTS.md` 与新版 AI 协作元规则：任务开始先读 `AGENTS.md` + `doc/memory.md`，任务结束按需更新 `doc/memory.md`（只写增量、精简、脱敏）。
