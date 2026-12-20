# AGENTS.md

- **项目名称**: 股票宽基资金实时监控面板（etf-radar）
- **核心技术栈**: Vite 5 + React 18 + TypeScript + Tailwind CSS v3 + ECharts 5 + lucide-react（前端）；Python 3.11 + requests（行情抓取与指标计算）；GitHub Actions + GitHub Pages（定时任务与静态托管）；同花顺金融数据开放 API（`https://fuyao.aicubes.cn`）
- **架构约定**:
  - **前端纯静态**：只读 JSON。数据入口 `src/services/dataSource.ts`（优先远端 `data` 分支 `latest.json`，失败回退站点内置 `public/data/latest.json`）；契约类型 `src/types/etf.ts`（`schemaVersion: 1`）；轮询 `src/hooks/useLatestData.ts`（60s，页面隐藏暂停）。
  - **页面模块**：`HeaderBar` / `RadarGauge` / `SummaryCards` / `BroadIndexDonut` / `VolumeSurgeChart` / `EtfRankingTable`（含 `Sparkline`、`SurgeBadge`）/ `GroupCards`；PC 12 列栅格 + 移动端单列；红涨绿跌。
  - **Python 分层**：`scripts/etf_universe.py`（25 只 ETF × 9 分组 + 全部阈值/权重常量，唯一调参入口）→ `scripts/calc_indicators.py`（无 IO 纯函数指标）→ `scripts/fetch_etf.py`（抓取编排 + 缓存 + 写出 latest.json）；`scripts/ths_client.py` 为 API 客户端；`scripts/probe_api.py` 为代码/名称/接口探测；`scripts/gen_mock.py` 生成 Mock。
  - **数据流**：Actions `update-data.yml` 交易时段每 5 分钟抓取 → 写 `data` 分支（孤儿分支，`commit --amend` + `force push` 保持单提交）：`latest.json` / `history.json` / `trading_days.json` / `intraday/<date>.json` / `fetch_status.json`；`deploy-pages.yml` 构建前端并部署 Pages（构建时注入 `VITE_DATA_BASE_URL`）。
  - **同花顺 API 边界**：仅开放基金快照、批量历史日线、指数快照、交易日历、标的检索；分时/高频与 ETF 申购净流入仅同花顺 AI 客户端 → 分时由自身每 5 分钟采样累积，预估净申购为估算模型（UI 必须标注“估算/非官方”）。
  - **口径同步**：前端图表着色阈值 `src/utils/theme.ts` 的 `SURGE_THRESHOLDS` 必须与 `scripts/etf_universe.py` 一致。
  - **敏感/本地文件**（均在 `.gitignore`）：`.env`、`.local-data/`、`data-branch/`、`push_git.bat`、`参考界面/`、`scripts/probe_report.json`。
- **常用命令**:
  - 前端：`npm install` → `npm run mock` → `npm run dev`；构建 `npm run build`；预览 `npm run preview`
  - API 探测：`python scripts/probe_api.py`
  - 真实抓取：`python scripts/fetch_etf.py --data-dir .local-data --force`（`--dry-run` 不落盘）
  - 单元测试：`python -m unittest discover -s scripts/tests -v`
  - 重新生成 Mock：`python scripts/gen_mock.py`
- **规则继承**: 遵循全局 `~/.codex/AGENTS.md`（约束先行 + 记忆先行、验证闭环、安全第一、真实客观）。每个任务开始必须先读本文件与 `./MEMORY.md`；学到新知识主动回写 `MEMORY.md`（凭据只记位置不记明文）。
