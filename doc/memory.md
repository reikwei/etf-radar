# Project Memory（踩坑与复用手册）

> 记录本项目的关键踩坑点、根因与已验证方案，以及可复用的代码/模块/命令，供后续 AI 与人工协作优先查阅。

## 一、踩坑记录（Pitfalls & Fixes）

### [Windows 控制台] Python 管道输出 ✓/✗ 触发 UnicodeEncodeError
- **现象**：`python scripts/probe_api.py 2>&1 | Select-Object` 末尾抛 `'gbk' codec can't encode character '\u2713'`。
- **根因**：管道输出时 Windows Python 用 GBK；改为 `encoding="utf-8"` 又会在 PowerShell 管道中乱码。
- **解决方案**：脚本顶部对 `sys.stdout/stderr` 执行 `reconfigure(errors="replace")`，保持原编码只替换不可编码字符。
- **涉及文件**：`scripts/probe_api.py`、`scripts/fetch_etf.py`、`scripts/gen_mock.py`。

### [前端响应式] 移动端整页被排行表撑宽（出现横向溢出）
- **现象**：390px 视口下整页可横向滚动，卡片右侧被裁掉。
- **根因**：CSS Grid 子项默认 `min-width: auto`，表格 `min-w-[940px]` 把栅格列撑宽。
- **解决方案**：`App.tsx` 中所有 `<section>` 加 `min-w-0`；表格保留 `overflow-x-auto` + 首列 sticky。验证 `document.documentElement.scrollWidth === clientWidth`。
- **涉及文件**：`src/App.tsx`、`src/components/EtfRankingTable.tsx`。

### [验证工具] Chrome headless 430 宽截图右侧被裁切（假溢出）
- **现象**：`--window-size=430,2400 --screenshot` 得到的图右侧缺失，误判为页面溢出。
- **根因**：Chrome 桌面窗口有最小宽度（约 500px），截图只是把更宽视口裁到 430。
- **解决方案**：用 CDP 真实模拟移动端：`--remote-debugging-port=9222` + Node 全局 WebSocket 发 `Emulation.setDeviceMetricsOverride` → `Page.navigate` → `Runtime.evaluate(scrollWidth)` → `Page.captureScreenshot`。
- **涉及文件**：临时脚本（不落仓库），结论已复核。

### [GitHub Actions] `data` 分支检出与「单 commit」维护
- **现象**：首次 `git worktree add --detach data-branch origin/data` 报找不到引用；直接累积 commit 会让仓库历史膨胀。
- **根因**：`actions/checkout` 默认浅克隆只取当前分支；每 5 分钟一次提交会产生大量对象。
- **解决方案**：先 `git fetch --no-tags origin data` 再 worktree；不存在则 `checkout --orphan data` + `git rm -rf .`；每次 `git commit --amend` + `git push --force origin HEAD:data`。失败时仍用 `always()` + `steps.fetch.outcome != 'skipped'` 推送 `fetch_status.json`。
- **涉及文件**：`.github/workflows/update-data.yml`。

### [同花顺 API] 参数名、时间戳与限流细节
- **现象**：快照 400/1001；休市日快照 `timestamp` 是服务器当前时间；偶发 429。
- **根因**：基金快照参数是单数 `thscode`，指数快照与历史批量是复数 `thscodes`；`timestamp` 表示数据组装时间而非交易日期；限流以 HTTP 429 / `code=4001` + `message`（`rate_limited`/`daily_limited`）返回。
- **解决方案**：交易日期改由交易日历推算；429 指数退避重试（最多 3 次），`daily_limited` 直接退出保留旧数据；`ThsClient` 统一解析信封。
- **涉及文件**：`scripts/ths_client.py`、`scripts/fetch_etf.py`。

### [算法] 休市日 `--force` 调试会把当日 bar 重复计入 20 日均线
- **现象**：周日实跑时 `paceRatio` 偏低、20 日均与当日成交额口径重叠。
- **根因**：历史缓存包含最近交易日完整 bar，而快照也是该日收盘数据，二者相加重复计算。
- **解决方案**：`build_market_data` 增加 `trade_date` 参数（由交易日历取最近交易日），过滤 `date < trade_date` 的 bar；新增单测覆盖。
- **涉及文件**：`scripts/fetch_etf.py`、`scripts/tests/test_fetch_etf.py`。

### [算法] 空数据雷达返回 17.5 分；`round` 银行家舍入
- **现象**：`compute_radar([], 0, 0, 0)` 得 17.5；`round(0.725, 2)` 得 0.72。
- **根因**：净流入/涨跌幅中性值 0 映射到 0.5；Python `round` 采用银行家舍入。
- **解决方案**：`compute_radar` 对空 `items` 提前返回全 0 + 低迷；测试用 0.726 或 `assertAlmostEqual`。
- **涉及文件**：`scripts/calc_indicators.py`、`scripts/tests/test_calc.py`。

### [GitHub 上线] 首次推送未触发 Actions、Pages 需手动开启、自定义域名配置
- **现象**：`push_git.bat` 推送成功（`* [new branch] main -> main`，71 objects），但 Actions 运行数为 0、`has_pages=false`、`reikwei.github.io/etf-radar/` 404。
- **根因**：新仓库首次推送未生成 workflow run；Pages 必须在 `Settings → Pages → Source` 手动选 `GitHub Actions`（不要点建议模板 Jekyll/Static HTML 的 Configure，会另建官方 workflow 冲突）；配置自定义域名后 `github.io/<repo>` 不再服务。
- **解决方案**：Actions 手动 Run workflow：`update-data`（休市日填 `force=true`）→ 自动创建 `data` 分支；`deploy-pages` → 发布。自定义域名在 Pages 页填 `etf.lq.hk`，DNS 用 4 条 A 记录 `185.199.108~111.153`，HTTPS 正常；上线地址 `https://etf.lq.hk/`。
- **已验证**：GitHub 海外 Runner 可正常访问 `fuyao.aicubes.cn`（`update-data` 首次运行 success，`data/latest.json` 为真实数据 `isMock:false`、`source:ths-fuyao`）；线上页面已成功拉取 `raw.githubusercontent.com/reikwei/etf-radar/data`。
- **涉及文件**：`.github/workflows/update-data.yml`、`.github/workflows/deploy-pages.yml`、`README.md`。

### [同花顺龙虎榜 API] range_days 不止 1/3、thscode 可空、date 省略默认上一交易日
- **现象**：真实返回出现 `range_days=10` 的重复记录、`thscode=null` 的可转债（113712 圣晖转债）；`hot_money` 榜的 `stock_items` 恒为空；当天省略 `date` 会取“上一个交易日”。
- **根因**：文档只列 1/3 日榜，实际还有 10 日榜；可转债无 thscode；游资榜只有 `hot_money_items[].rows`；默认日期按已完成交易日。
- **解决方案**：按 `ticker` 去重并保留最小 `range_days`；游资榜股票列表由各席位 `rows` 聚合（累加 `hot_money_item_net_value`）；盘后抓当日必须显式传 `date`（交易日历算）；16:00/17:30 早轮 `stock_count < LONGHU_EARLY_MIN_STOCK_COUNT(20)` 不覆盖旧快照，19:00 最终轮写入。
- **涉及文件**：`scripts/calc_longhu.py`、`scripts/fetch_longhu.py`、`scripts/etf_universe.py`。

### [同花顺涨跌停池 API] date_ms 必填、偶发 404、池数量与统计口径不同
- **现象**：`limit-up-pool` 不带 `date_ms` 默认查服务器当前自然日（周末返回空）；带上海零点毫秒戳可取历史交易日；偶发一次 HTTP 404 后重试即恢复；`limit-up-statistics.limit_up_stock_count`(50) 与涨停池条数(57) 不一致（池含 ST/新股等）。
- **根因**：池接口无默认交易日参数；上游网关偶发抖动；统计口径与股票池口径不同。
- **解决方案**：`date_ms_of(trade_date)` 计算上海零点毫秒；单页 `size=200` 自动翻页；`ThsClient` 对非 JSON/404 已有退避重试；情绪条以 statistics 为准并额外显示「涨停池」数量；涨停池实测与龙虎榜 72 只重合 27 只、炸板池重合 2 只、跌停池重合 15 只。
- **涉及文件**：`scripts/ths_client.py`、`scripts/fetch_longhu.py`、`scripts/calc_longhu.py`。

### [前端渲染] 仪表盘分数被指针穿过；本地真实数据被标 Mock
- **现象**：ECharts gauge 的 `detail` 与指针重叠；把真实 `latest.json` 放入 `public/data` 仍显示“演示数据（Mock）”。
- **根因**：`detail` 位于圆心上方与指针路径重叠；`dataSource.ts` 回退分支强行 `isMock: true`。
- **解决方案**：分数/评级改用 HTML 叠层放仪表盘下方，隐藏 `detail/title`；回退分支保留数据自身 `isMock` 字段。
- **涉及文件**：`src/components/RadarGauge.tsx`、`src/services/dataSource.ts`。

## 二、可复用方案与组件（Reusable Patterns）

### 同花顺 API 客户端（含 429 退避）
- **位置/调用方式**：`scripts/ths_client.py` 的 `ThsClient(api_key)`；方法 `search_ticker` / `fund_snapshot` / `fund_historical_batch` / `index_snapshot` / `trading_days`。
- **适用场景**：任何需要调用 `fuyao.aicubes.cn` 的脚本；自带信封解析、超时、`rate_limited` 退避、`daily_limited` 抛 `ThsDailyLimitError`。
- **注意事项**：`api_key` 仅从环境变量/`.env` 读取；`fund_snapshot` 单次 ≤100 码、`historical-batch` ≤10 码。

### 指标纯函数库（前后端口径同源）
- **位置/调用方式**：`scripts/calc_indicators.py`（交易分钟、量比、pace、爆量分级、估算净申购、雷达、分组/市场汇总）。
- **适用场景**：抓取脚本、Mock 生成、单测复用；阈值/权重一律读 `scripts/etf_universe.py`。
- **注意事项**：修改阈值时同步 `src/utils/theme.ts` 的 `SURGE_THRESHOLDS`；不要在其中引入 IO。

### 与真实数据同构的 Mock 生成器
- **位置/调用方式**：`python scripts/gen_mock.py` → `public/data/latest.json`（固定随机种子）。
- **适用场景**：前端开发、离线兜底、演示；生成 25 只 ETF、9 分组、48 个采样点、四种爆量徽章。
- **注意事项**：改 `latest.json` schema 时同步 `src/types/etf.ts` 与 Mock 契约测试（`test_calc.py::MockPayloadTest`）。

### 前端数据源回退封装
- **位置/调用方式**：`src/services/dataSource.ts` 的 `loadLatest()`；`useLatestData()` 每 60s 轮询（页面隐藏暂停）。
- **适用场景**：静态站点「远端 JSON 优先 + 本地兜底」；`VITE_DATA_BASE_URL` 为空时只读站点内置 JSON。
- **注意事项**：远端请求带 `?v=时间戳` 与 `cache: 'no-store'`；数据合法校验基于 `schemaVersion` 与关键字段。

### ECharts 通用封装
- **位置/调用方式**：`src/components/ReactECharts.tsx`（`<ReactECharts option={...} className="h-[...] w-full" />`）。
- **适用场景**：需要随容器自适应的 ECharts 图表；用 `ResizeObserver` 自动 resize、卸载时 dispose。
- **注意事项**：`option` 用 `useMemo` 生成；容器必须有明确高度。

### GitHub Actions 工作流模板
- **位置/调用方式**：`.github/workflows/update-data.yml`（5 条 UTC cron 对应北京时间 09:30–11:30 / 13:00–15:00 + 15:00 收盘）、`deploy-pages.yml`（`npm ci` → `npm run build` → Pages）。
- **适用场景**：静态站点 + 定时数据更新的零服务器方案。
- **注意事项**：`update-data` 需要仓库 Secret `THS_API_KEY` 与 `contents: write`；`deploy-pages` 需要 Pages Source 设为 GitHub Actions。

### 页脚访问计数器（不蒜子 JSONP）
- **位置/调用方式**：`src/hooks/useVisitCounter.ts` 的 `useVisitCounter()`；`App.tsx` 页脚渲染 `sitePv / siteUv / pagePv`；请求 `https://busuanzi.ibruce.info/busuanzi?jsonpCallback=<随机名>`。
- **适用场景**：GitHub Pages 等纯静态站展示“本站总访问 / 访客 / 本页访问”，不引入官方 `busuanzi.pure.mini.js`（它直接按 id 写 DOM）。
- **注意事项**：必须等 React 页脚挂载后再发 JSONP（官方脚本回调常早于 SPA 首屏挂载，数字填不进去）；`referrerPolicy='no-referrer-when-downgrade'` 带 Referer 按域名归类；6s 超时/失败静默隐藏；`localhost/127.0.0.1` 跳过不发请求；StrictMode 开发态会双发请求（生产不受影响）；“起始数字”通过 `VISIT_COUNTER_BASE` 基数叠加（仅展示层，全 0 即真实值）。

### 龙虎榜数据层（抓取 + 纯函数汇总 + 席位抽样 / 连板天梯）
- **位置/调用方式**：`scripts/calc_longhu.py`（`dedupe_stocks` / `build_boards` / `build_summary(exclude_bond)` / `build_limit_board` / `enrich_boards` / `build_sentiment` / `game_tag` / `classify_department` / `group_departments` / `build_seat_detail` / `attach_seat_details` / `build_seat_detail_meta` / `build_ladder` / 历史 helpers / `evaluate_readiness`）+ `scripts/fetch_longhu.py`（`--date`、`--force`、`--dry-run`、`--backfill-history N`、`--backfill-detail M`、`--seat-detail-top N` 默认 20）；输出 `data` 分支 `longhu.json` / `longhu_history.json` / `longhu/<date>.json`（保留 5 日）/ `longhu_status.json`。
- **适用场景**：`update-longhu.yml` 盘后 16:00 / 17:30 / 19:00 三轮抓取（每轮约 28 请求：3 榜 + 3 池 + 1 涨停统计 + 1 连板天梯 + Top20 席位明细各 1 请求，间隔 0.12s）；本地回补 `python scripts/fetch_longhu.py --data-dir .local-data --date 2026-12-18 --backfill-history 10 --backfill-detail 1`（缺失日期才请求；回补明细不含席位抽样/天梯）。
- **注意事项**：金额保留原始「元」、涨跌幅/比例保留小数；`hot_money` 席位 `buying` 等于 rows 的 `hot_money_item_net_value` 之和（已实测），故 `buyingExBond/stockCountExBond` 可精确排除可转债；`dragon-tiger-stock-institution` **无单席位金额**（仅 `name` + `department_id`），同日多 range 时取最小 `range_days`；`limit-up-ladder` 无入参返回近 30 日，只压缩存“每日统计 + 当日梯队”；正常 cron 不带 `--backfill-*` 不回溯历史；与 `update-data.yml` 共用 `concurrency: group: update-data`。

### 独立静态子页面（public/longhu/index.html）
- **位置/调用方式**：`public/longhu/index.html` 自包含（内联 CSS/JS、无构建依赖），Vite 原样复制到 `dist/longhu/` → Pages 路径 `etf.lq.hk/longhu/`；数据读同一 `data` 分支 `longhu.json`（8s 超时回退 `./mock.json`）。
- **适用场景**：需要挂在主站子目录、又不想动主站 Vite 多入口/路由的独立看板页。
- **注意事项**：主站链接用相对路径 `./longhu/`，子页返回 `../`；纯 JS 渲染所有接口字符串必须 `esc()`，可点击行用 `role=button tabindex=0` + Enter/Space。

## 三、架构决策与约束备忘（Key Decisions）

- **零服务器架构**：GitHub Actions 抓取 + GitHub Pages 前端 + `data` 孤儿分支（单 commit amend+force）。不采用每 5 分钟新 commit（历史膨胀）；不采用前端直连行情源（CORS、密钥泄露、限流）。
- **数据源固定同花顺开放 API**：不引入 AkShare/东财等（用户指定 + 单一数据口径）；分时/高频与 ETF 申购净流入仅同花顺 AI 客户端 → 日内走势与 5 分钟爆量靠自身每 5 分钟采样累积，预估净申购用 `heuristic-v1` 估算并强制标注“估算/非官方”。
- **请求预算**：每轮仅 ETF 快照 + 指数快照 2 个请求；历史日线每日首轮刷新（3 批）；交易日历按区间缓存 → 约 100 请求/天，适配未知配额。
- **失败保护**：抓取失败绝不覆盖 `latest.json`；页面按 `generatedAt` 超 15 分钟显示“可能非最新”；失败状态写入 `fetch_status.json`。
- **口径单一来源**：阈值/权重/ETF 清单只在 `scripts/etf_universe.py`；前端仅保留图表着色所需的最小阈值副本并须同步。
- **交易日与 20 日均线**：交易日由日历判定；`trade_date` 之前的历史 bar 才计入 20 日均线，保证休市日调试与交易时段口径一致。
- **收盘缓冲区 30 分钟**：GitHub Actions cron 常延迟 5–20 分钟，`SESSION_BUFFER_END_MINUTES` 从 5 放宽到 30，避免 15:00 收盘快照因窗口校验被整轮跳过；15:00 后 `elapsed` 固定 240，`delta_minutes` 用 `elapsed` 差计算不会虚增。
- **龙虎榜三轮抓取 + 未就绪保护**：交易日 16:00 / 17:30 / 19:00（UTC `0 8`、`30 9`、`0 11`，周一至周五）；16:00/17:30 早轮全部榜去重标的数 `< 20` 视为未发布完整、保留旧 `longhu.json`，19:00 最终轮不设门槛；每天把完整明细归档到 `longhu/<date>.json`（仅保留最近 5 日），另维护 `longhu_history.json`（近 10 日净额 summary + `detailDates`）；回补只在显式 `--backfill-history/--backfill-detail` 时发请求。
- **龙虎榜增强字段口径（不做假数据）**：封板质量来自 `limit-up-pool`（limit_up_time/open_times/seal_money/max_seal_money/continue_day_text/limit_up_reason）、`limit-break-pool`（open_times/首末封板/换手率）、`limit-down-pool`（首末跌停/换手率）；情绪来自 `limit-up-statistics`；“交易所上榜类型（偏离值/换手率/连续三日）”“流通市值”“全量换手率”开放 API 不提供 → 只用题材/涨停原因、净额占比、炸板/跌停池换手率替代，页面文案不冒充；北向/量化席位无全量数据（个股前五席位明细需 72 请求/轮，暂不做）；“锁仓”不下结论，只做连续上榜/席位再现等可验证信号。
- **北向观察 / Top N 席位抽样与连板天梯（Phase C）**：开放 API 无北向净流入数据，唯一可观察口径是龙虎榜个股买卖前五席位里的「深股通专用/沪股通专用」。为控请求量，仅对全部榜按 |净额| 取前 20 只 A 股逐只抓 `dragon-tiger-stock-institution`（1 请求/只，间隔 0.12s，失败逐只跳过；无单席位金额，仅名称+ID；多个 range 取最小 `range_days`），前端明确标注“Top N 抽样”，不写成全市场北向资金；营业部标签为名称启发式（北向=深股通/沪股通专用，机构=机构专用，拉萨系=东方财富拉萨营业部，其余=营业部）。连板天梯用 `limit-up-ladder`（1 请求返回近 30 日，无入参），只压缩存“每日统计（连板家数/最高板/次日封板率）+ 当日梯队明细”，避免 `data` 分支膨胀；历史归档（`--backfill-detail`）不含席位抽样/天梯，前端在旧归档下自动隐藏对应面板。
