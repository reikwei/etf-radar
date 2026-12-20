# MEMORY.md

> 最后更新：2026-12-20

## 1. 架构决策与设计选择

- **零服务器架构**：GitHub Actions 定时抓取 + GitHub Pages 静态前端 + `data` 孤儿分支承载 JSON。选孤儿分支并 `commit --amend` + `git push --force` 是为了避免每 5 分钟一个 commit 把仓库历史撑爆（分支永远 1 个 commit）。
- **前端读远端数据用 `https://raw.githubusercontent.com/<owner>/<repo>/data/latest.json?v=<时间戳>`**：raw 域名带 `Access-Control-Allow-Origin: *`，`?v=` 绕过约 5 分钟 CDN 缓存；本地开发不设 `VITE_DATA_BASE_URL` 时读 `public/data/latest.json`（`isMock` 保留数据自身值，不强制改写）。
- **同花顺开放 API 边界**（2026-12 探测结论）：开放 `/api/fund/market/snapshot`（≤100 代码）、`/api/fund/market/historical-batch`（≤10 代码，仅 1d）、`/api/a-share-index/prices/snapshot`、`/api/a-share/calendar/trading-days`、`/api/meta/tickers/search`；**高频分时与宽基 ETF 申购净流入仅同花顺 AI 客户端**。因此：日内 Sparkline 与 5 分钟爆量由自身采样累积（`intraday/<date>.json`），预估净申购用 `heuristic-v1` 估算公式。
- **请求预算**：每轮仅 2 个请求（ETF 快照 + 指数快照）；历史日线每日首轮刷新一次（3 批）；交易日历缓存区间（今天-40 天 ~ 今天+20 天）；约 100 请求/天。
- **交易日判定以交易日历为准**：今天开市→今天；休市日 `--force` 调试→最近一个交易日 `trade_date`，并在计算 20 日均线时排除 `date >= trade_date` 的历史 bar，避免重复计入。
- **口径集中在 `scripts/etf_universe.py`**：25 只 ETF × 9 分组、爆量阈值 1.5/2.5/4.0、时段系数 1.8/1.3/1.2、雷达五维权重 30/20/20/15/15、评级区间 30/50/70/85。改口径只动这里（前端 `SURGE_THRESHOLDS` 同步）。
- **cron（UTC）**：`30,35,40,45,50,55 1`（09:30-09:55）、`*/5 2`（10:00-10:55）、`0,5,10,15,20,25,30 3`（11:00-11:30）、`*/5 5-6`（13:00-14:55）、`0 7`（15:00 收盘），均周一至周五。
- **抓取失败保护**：失败不覆盖 `latest.json`；`daily_limited` 退出码 0 保留旧数据；失败也把 `fetch_status.json` 推到 data 分支（workflow 中 commit 步骤用 `always()` + `steps.fetch.outcome != 'skipped'`）。

## 2. 踩坑记录与特性避坑

- **Windows 控制台编码**：管道输出时 Python 默认 GBK，打印 `✓/✗` 会 `UnicodeEncodeError`；脚本统一 `stream.reconfigure(errors="replace")`。**不要**改成 `encoding="utf-8"`（PowerShell 管道会乱码）。
- **Chrome headless 截图**：`--window-size=430` 受最小窗口宽度限制导致右侧被裁切（看似移动端溢出）；验证移动端改用 CDP `Emulation.setDeviceMetricsOverride`（脚本思路：`node` + 全局 WebSocket + `Page.captureScreenshot`），同时查 `document.documentElement.scrollWidth == clientWidth`。
- **CSS Grid 溢出**：Grid 子项默认 `min-width:auto`，表格 `min-w-[940px]` 会把移动端整页撑宽；所有 `<section>` 需加 `min-w-0`。
- **Git worktree + data 分支**：`git worktree add --detach data-branch origin/data` 前必须先 `git fetch --no-tags origin data`，否则本地没有 `origin/data` 引用；首次无 data 分支时走 `git checkout --orphan data` + `git rm -rf .` 再写入数据文件。
- **同花顺 API 细节**：`/api/fund/market/snapshot` 参数是 `thscode`（单数）；`/api/a-share-index/prices/snapshot` 和 `/historical-batch` 是 `thscodes`（复数）；信封 `code=0` 成功；429/`code=4001`，`message=rate_limited` 退避、`daily_limited` 停当日重试；**快照 `timestamp` 在休市日返回服务器当前时间，不能用来判定交易日期**。
- **官方 ETF 名称**：同花顺命名风格为「沪深300ETF华泰柏瑞」等，`/api/meta/tickers/search?asset_type=fund-etf` 可校验；`159339` 实为 **A500ETF银华**（不是南方 A500）。25 只清单已按官方名回填。
- **算法边界**：空数据 `compute_radar([])` 曾返回 17.5（中性映射），已改为全 0/低迷；`round(0.725, 2)` 银行家舍入得 0.72（单测注意）；第一个采样点用“开盘至当前”的增量与时长，同分钟重复运行会先弹出上一同分钟采样再计算；Sparkline 由当天采样价格累积，不足 2 点时用 `[open, last]` 兜底。
- **前端细节**：仪表盘分数用 HTML 叠层显示（ECharts detail 会被指针穿过）；`isMock` 只读数据字段；采样点 < 3 个时在爆量图上显示提示；`vite preview` 进程会缓存旧 `index.html`，重新构建后需重启 preview 再截图验证。
- **编辑器工具**：单次写入控制在 6000 字符内；修改已有文件需提供精确 `old_text`（整文件重写可先删除再创建）。

## 3. 环境变量与配置路径 (仅记位置，不记明文)

- `THS_API_KEY`：本机在项目根 `.env`（已 gitignore）；线上在 GitHub 仓库 Secrets（`Settings → Secrets and variables → Actions`）。
- `.env` 可选键（仅本机 `push_git.bat` 读取的白名单）：`TARGET_REPO`、`TARGET_BRANCH`、`TARGET_REMOTE`、`GIT_PROXY`、`GIT_USER_NAME`、`GIT_USER_EMAIL`、`PUSH_GIT_TOKEN`、`GITHUB_TOKEN`、`GH_TOKEN`、`GITHUB_REPO_URL`（另有 `PUSH_GIT_SKIP_PROXY=1` 跳过代理）。
- `VITE_DATA_BASE_URL`：`deploy-pages.yml` 构建时注入 `https://raw.githubusercontent.com/${{ github.repository }}/data`；本地不设置则读站点内置 Mock。
- 本地数据目录：`.local-data/`（gitignore）；线上 data 分支检出到 `data-branch/`（gitignore）。
- 探测报告：`scripts/probe_report.json`（gitignore）。
- 对外地址：GitHub 仓库 `https://github.com/reikwei/etf-radar`（当前为空仓库）；计划页面 `https://reikwei.github.io/etf-radar/`。
- 本地推送脚本：`push_git.bat`（gitignore，含个人仓库/代理/邮箱配置，**禁止上传**）；本机代理默认 `socks5://127.0.0.1:7895`。

## 4. 用户偏好与纠正记录

- **用户纠正（2026-12-20）**：项目启动时未按全局宪法（`~/.codex/AGENTS.md`）先创建根目录 `AGENTS.md` 与 `MEMORY.md`；已补建。后续所有任务必须先检查/读取这两个文件，再动手改文件。
- **用户要求**：`push_git.bat` 等本地私有脚本不得上传 GitHub（已加入 `.gitignore` 并验证 `git check-ignore`、`git ls-files` 无 `.bat`）；`参考界面/` 截图仅本地参考，不随仓库发布。
- **产品偏好**：数据源固定同花顺开放 API；前端纯静态托管 GitHub Pages；交易时段 09:30–11:30 / 13:00–15:00 每 5 分钟抓取；A 股红涨绿跌；预估净申购必须标注估算/非官方；中文沟通、结论先行、改完必须本地验证（build / 单测 / 截图 / 真实数据探测）。
