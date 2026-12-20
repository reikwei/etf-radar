# 宽基 ETF 资金实时监控面板

一个零服务器成本的「宽基 ETF 资金实时监控」看板：**GitHub Actions** 在 A 股交易时段每 5 分钟抓取同花顺开放 API 行情 → Python 计算指标并写入 `data` 分支的 `latest.json` → **GitHub Pages** 托管的静态前端（Vite + React + TypeScript + Tailwind + ECharts）读取并渲染。

> 复刻自参考视频中的「国家队 ETF 动向监控面板」6 大模块：动向雷达 0–100 分、9 大宽基资金分布双环形图、盘中爆量 vs 20 日均线、25 只核心宽基 ETF 实时排行（含内联 Sparkline 与三级爆量徽章）、分组速览卡片。支持 PC 与移动端响应式。
>
> 另含独立页面 **`https://etf.lq.hk/longhu/` — 龙虎榜机构与游资观察**（全部榜 / 机构榜 / 游资榜双向资金条、封板质量与情绪条、机构游资博弈标签、Top N 买卖前五席位与营业部/北向标签、活跃席位概念聚集、连板天梯近 30 日、近 10 日净额走势与历史交易日切换、一句话复盘、排除可转债/仅北向现身开关；交易日盘后 16:00 / 17:30 / 19:00 三轮抓取）。

---

## 一、架构

```
                   ┌────────────────────── GitHub 仓库（公开） ──────────────────────┐
 定时 09:30-11:30  │  main 分支                    data 分支（孤儿分支，恒定 1 个 commit）│
 13:00-15:00 每5分 │  ├─ src/ 前端源码              ├─ latest.json       最新快照        │
 ┌───────────────► │  ├─ scripts/ Python 脚本       ├─ history.json      20日历史（每日）│
 │ update-data.yml │  ├─ .github/workflows/        ├─ trading_days.json 交易日历缓存   │
 │                 │  └─ package.json 等           ├─ intraday/YYYY-MM-DD.json 当日采样 │
 │                 │        │ push                 └─ fetch_status.json 最近一次抓取状态 │
 │                 │        ▼                                      ▲                   │
 │                 │  deploy-pages.yml ──► GitHub Pages（前端静态站点）                 │
 │                 │        │ fetch latest.json?v=时间戳（每 60s 轮询）                 │
 │                 └────────┼──────────────────────────────────────┼───────────────────┘
 │  同花顺开放 API           │ 用户浏览器                           │
 └── https://fuyao.aicubes.cn（scripts/fetch_etf.py 用 X-api-key，Key 仅存 GitHub Secrets）
```

**为什么这样设计**

- API Key 只存在 GitHub Secrets（`THS_API_KEY`），前端永远是纯静态页面，不暴露密钥。
- 每 5 分钟打包一个 commit 会让仓库历史膨胀，因此 `data` 分支每次 `commit --amend` + `git push --force`，永远只有 1 个 commit。
- 前端用 `https://raw.githubusercontent.com/<owner>/<repo>/data/latest.json?v=<时间戳>` 读取（raw 域名带 `Access-Control-Allow-Origin: *`，`?v=` 绕过约 5 分钟的 CDN 缓存）；远端不可用时自动回退到随站点打包的 Mock 数据。
- 抓取失败 / 非交易日 / 非交易时段不会覆盖 `latest.json`，页面顶部会按数据时间提示「可能非最新」。

---

## 二、同花顺开放 API 使用说明

| 能力 | 接口 | 状态 | 用途 |
|---|---|---|---|
| 场内基金行情快照（≤100 个代码） | `GET /api/fund/market/snapshot?thscode=...` | ✅ 开放 | 25 只 ETF 一次批量：最新价、涨跌幅、成交量、成交额、日内高低 |
| 场内基金批量历史日线（≤10 个代码） | `GET /api/fund/market/historical-batch` | ✅ 开放 | 20 日均成交额、5 日均量（量比基准），每日缓存一次（3 次请求） |
| 指数行情快照 | `GET /api/a-share-index/prices/snapshot?thscodes=000001.SH` | ✅ 开放 | 顶部「上证指数」点位与涨跌幅 |
| 交易日历 | `GET /api/a-share/calendar/trading-days` | ✅ 开放 | 节假日休市判断 |
| 标的检索 | `GET /api/meta/tickers/search?q=510300&asset_type=fund-etf` | ✅ 开放 | 校验 25 只 ETF 代码与中文名 |
| 单日分时 / 1 分钟高频 | `/api/a-share/high-frequency/*` | ❌ 仅同花顺 AI 客户端 | **日内迷你走势与 5 分钟爆量由面板自己每 5 分钟采样累积** |
| 宽基 ETF 申购净流入 | `/api/fund/etf-flow/net-inflow-historical` | ❌ 仅同花顺 AI 客户端（T+1） | **"预估净申购"采用估算模型，UI 明确标注为估算** |

- Base URL：`https://fuyao.aicubes.cn`；请求头 `X-api-key: <key>`（同花顺账号登录文档站 →「API Key 管理」创建）。
- 限流：HTTP 429 / `code=4001`，`message` 为 `rate_limited`（退避重试）或 `daily_limited`（当日停止重试，保留旧数据）。
- 每次定时任务只打 **2 个接口**（ETF 快照 + 指数快照）+ 每日一次的历史（3 次）与日历（1 次），约 100 次请求/天。

---

## 三、快速开始（本地）

环境：Node ≥ 18（开发用 24）、Python ≥ 3.11。

```bash
# 1. 前端依赖
npm install

# 2. 生成演示用 Mock 数据（public/data/latest.json，固定随机种子，不联网）
npm run mock

# 3. 启动本地开发（读取 Mock 数据）
npm run dev            # http://127.0.0.1:5173

# 4. 生产构建（TypeScript 严格检查 + 打包到 dist/）
npm run build
npm run preview        # http://127.0.0.1:4173
```

### 接入真实 API（本地联调）

```bash
# 0) 配置 API Key（.env 已被 .gitignore 忽略）
cp .env.example .env   # 编辑 .env：THS_API_KEY=<你的 key>

# 1) 阶段 0：探测 Key、25 只 ETF 代码/名称与各接口可用性
python scripts/probe_api.py

# 2) 抓取真实数据到本地数据目录 .local-data/（非交易时段加 --force 调试）
python scripts/fetch_etf.py --data-dir .local-data --force
python scripts/fetch_etf.py --data-dir .local-data --force --dry-run   # 只计算不写文件

# 3) 用本地真实数据预览前端
$env:VITE_DATA_BASE_URL = ''   # PowerShell；或临时把 .local-data/latest.json 复制到 public/data/ 后 npm run dev

# 4) 单元测试（34 个用例，覆盖时段、爆量、雷达、汇总与采样累计）
python -m unittest discover -s scripts/tests -v
```

---

## 四、部署到 GitHub Pages（一次性配置）

> 本项目实际仓库：`reikwei/etf-radar`，已上线地址：`https://etf.lq.hk/`（GitHub Pages 自定义域名；DNS 为 4 条 A 记录指向 `185.199.108.153 / 185.199.109.153 / 185.199.110.153 / 185.199.111.153`。配置自定义域名后 `reikwei.github.io/etf-radar/` 不再提供服务）。

1. **推送本目录到 `main` 分支**（默认分支使用 `main`；`master` 也可，部署工作流两者都监听）。

   方式 A：直接运行本机的 `push_git.bat`（该脚本已被 `.gitignore` 忽略、不会上传到仓库；默认使用代理 `socks5://127.0.0.1:7895`，不需要代理时先执行 `set PUSH_GIT_SKIP_PROXY=1`）。

   方式 B：手动命令：

   ```bash
   git add -A
   git commit -m "feat: 宽基 ETF 资金实时监控面板"
   git remote add origin https://github.com/reikwei/etf-radar.git
   git push -u origin main
   ```

2. **添加 API Key Secret**：仓库 `Settings → Secrets and variables → Actions → New repository secret`，Name 填 `THS_API_KEY`，Value 填同花顺 API Key。

3. **开启 Pages**：仓库 `Settings → Pages → Build and deployment → Source` 选择 **GitHub Actions**（不是 Deploy from a branch；页面里出现的 Jekyll / Static HTML 建议模板**不要点 Configure**，否则会另建官方 workflow 与 `deploy-pages.yml` 冲突）。需要自定义域名时在同一页 `Custom domain` 填 `etf.lq.hk` 并保存，然后在 DNS 服务商添加 4 条 A 记录指向上述 GitHub Pages IP，等待校验通过并勾选 Enforce HTTPS。

4. **首次手动触发数据抓取**：`Actions → update-data → Run workflow`（非交易时段测试可把 `force` 填 `true`）。成功后会自动创建 `data` 分支并写入 `latest.json`；前端每 60 秒轮询即可看到真实数据（顶部「演示数据（Mock）」标识消失）。这一步同时也验证 GitHub Actions 海外 Runner 能否访问 `fuyao.aicubes.cn`，若失败请按「七、已知限制与排查」处理。

5. 之后每个交易日（周一至周五，节假日由交易日历自动跳过）的 `09:30-11:30`、`13:00-15:00`（北京时间）每 5 分钟自动抓取一次；`15:00` 额外抓取一次收盘快照。

> 定时表达式（UTC）：`30,35,40,45,50,55 1`、`*/5 2`、`0,5,10,15,20,25,30 3`、`*/5 5-6`、`0 7`，均为周一至周五。

---

## 五、目录结构

```text
├─ .github/workflows/
│  ├─ update-data.yml           # 交易时段每 5 分钟抓取 → amend 推送到 data 分支
│  └─ deploy-pages.yml          # main 前端变更 → 构建 → 部署 GitHub Pages
├─ public/data/latest.json      # Mock 数据（本地开发 + 线上远端不可用时兜底）
├─ src/
│  ├─ components/               # ReactECharts / RadarGauge / SummaryCards / BroadIndexDonut /
│  │                            # VolumeSurgeChart / EtfRankingTable / Sparkline / SurgeBadge /
│  │                            # GroupCards / HeaderBar
│  ├─ hooks/useLatestData.ts    # 60s 轮询（页面不可见时暂停）+ 手动刷新
│  ├─ services/dataSource.ts    # 远端 data 分支 → 回退本地 Mock，统一数据入口
│  ├─ types/etf.ts              # latest.json schema v1 类型定义
│  ├─ utils/format.ts, theme.ts # 格式化（红涨绿跌）、图表配色与阈值常量
│  └─ App.tsx / main.tsx / index.css
├─ scripts/
│  ├─ etf_universe.py           # 25 只 ETF × 9 分组 + 所有阈值/权重常量（调参入口）
│  ├─ calc_indicators.py        # 指标纯函数（时段、量比、爆量、估算净申购、雷达、汇总）
│  ├─ ths_client.py             # 同花顺 API 客户端（超时/重试/429 退避）
│  ├─ fetch_etf.py              # 抓取编排：缓存 → 快照 → 计算 → 写 latest.json / intraday
│  ├─ probe_api.py              # 阶段 0 探测：Key、25 只代码/名称、各接口
│  ├─ gen_mock.py               # 生成演示 Mock 数据（复用 calc_indicators）
│  ├─ calc_longhu.py            # 龙虎榜纯函数（去重/汇总/封板质量/博弈标签/席位标签/连板天梯/历史）
│  ├─ fetch_longhu.py           # 龙虎榜盘后三轮抓取 + 涨跌停池 + 连板天梯 + Top N 席位 → longhu.json / longhu_history.json / longhu/<date>.json
│  ├─ gen_longhu_mock.py        # 生成龙虎榜 Mock（mock.json + mock-history.json）
│  └─ tests/                    # unittest：test_calc.py + test_fetch_etf.py + test_longhu.py（68 用例）
├─ public/longhu/index.html     # 龙虎榜机构与游资观察页（/longhu/，自包含静态页）+ mock.json + mock-history.json
├─ AGENTS.md                    # 项目宪法：技术栈 / 常用命令 / 目录职责 / 编码规范 / 安全红线
├─ doc/memory.md                # 项目记忆文档：踩坑记录 / 可复用方案 / 架构决策（doc/隐私/ 等已忽略，不上传）
├─ package.json / vite.config.ts / tailwind.config.js / postcss.config.js / tsconfig.json
├─ .env.example                 # THS_API_KEY=...
└─ README.md
```

---

## 六、龙虎榜机构与游资观察（`/longhu/`）

- **地址**：`https://etf.lq.hk/longhu/`（独立静态页 `public/longhu/index.html`，自包含、不依赖主站打包；主站页脚有入口链接，子页可返回 `../`）。
- **数据源**：`GET /api/a-share/special-data/dragon-tiger-list?board_type={all|org|hot_money}&date=YYYY-MM-DD`（3 个请求）+ 涨跌停/炸板/跌停池 `limit-up-pool` / `limit-break-pool` / `limit-down-pool`（`date_ms` 为上海零点毫秒、`size=200` 自动翻页）+ `limit-up-statistics` + 连板天梯 `limit-up-ladder`（1 请求返回近 30 日）+ 个股买卖前五席位 `dragon-tiger-stock-institution`（按 |净额| 取前 N=20 只 A 股逐只 1 请求，间隔 0.12s，`--seat-detail-top` 可调/为 0 关闭；无单席位金额，只返回席位名称+ID）。每轮约 28 个请求；盘后抓当日必须显式传 `date`，接口省略 date 会取上一交易日。
- **抓取节奏**：交易日盘后 **16:00 / 17:30 / 19:00**（北京时间）三轮 —— `.github/workflows/update-longhu.yml`（UTC `0 8`、`30 9`、`0 11`，周一至周五；与 `update-data` 共用 `concurrency: group: update-data`）。输出 `data` 分支：`longhu.json`（最新快照，含 `sentiment` / `summaryExBond` / `seatDetailMeta` / `ladder` / 每股 `limitBoard`、`gameTag`、`isBond`、`seatDetail`）、`longhu_history.json`（近 10 日净额 summary + `detailDates`）、`longhu/<date>.json`（完整明细，保留最近 5 个交易日）、`longhu_status.json`（最近一次抓取状态）。
- **指标口径**：上榜股票 = 全部榜去重标的数（含可转债；`summaryExBond` 与「排除可转债」开关使用剔除后的口径）；全榜净额 = 买入额 − 卖出额；机构净额 = 全部榜 `org_net_value` 汇总；活跃游资 = `hot_money` 席位中 `buying` 最大者（剔除可转债时用 `buyingExBond`）。同一标的当日/3 日/10 日榜并存时保留最小 `range_days`；金额保留原始元、比例/涨跌幅保留小数；净额与上榜只描述公开榜单结构，不构成投资建议。
- **封板质量 / 情绪 / 博弈标签**：`limitBoard`（涨停：首次封板时间、开板次数、封单额、峰值封单额、连板、涨停原因；炸板：开板次数、首/末封板时间、换手率、成交额；跌停：首/末跌停时间、换手率）；情绪条优先用 `limit-up-statistics`（封板率、涨停家数、开板家数、连板分布）并以三池数量兜底；`gameTag` 由机构净额与游资净额符号生成（机构游资共振 / 机构买·游资砸 / 游资接·机构砸 / 机构游资共振卖出）。**开放 API 不提供**「交易所上榜类型（偏离值/换手率/连续三日）」「流通市值」「全量换手率」，页面只展示可验证字段（题材/涨停原因、净额占比、炸板/跌停池换手率），不伪造。
- **北向观察 / Top N 买卖前五席位**：开放 API 无北向净流入数据，唯一可观察口径是龙虎榜个股买卖前五席位中的「深股通专用 / 沪股通专用」。每轮按 |净额| 取前 20 只 A 股抓 `dragon-tiger-stock-institution`（无单席位金额；多个 `range_days` 取最小；失败逐只跳过并降级），页面用「北向买入 / 北向卖出 / 北向双向」徽章 + 「仅北向现身」开关 + 详情买入/卖出前五席位标签展示，并明确标注 **Top N 抽样，非全市场北向净流入**。营业部标签为名称启发式：北向（深股通/沪股通专用）、机构（机构专用）、拉萨系（东方财富拉萨营业部）、营业部（其余）。
- **连板天梯（近 30 日）**：`limit-up-ladder` 1 个请求返回近 30 个交易日连板梯队；`build_ladder` 只保留每日统计（连板家数、最高板、次日封板率 `promotionRate` 由 `seal_nextday` 计算）+ 当日各板位股票明细，用柱状图展示近 30 日连板家数（柱色随最高板加深），tooltip 含次日封板率。
- **未就绪保护**：16:00/17:30 早轮全部榜去重标的数 `< 20`（`scripts/etf_universe.py` 的 `LONGHU_EARLY_MIN_STOCK_COUNT`）视为未发布完整，不覆盖旧快照；19:00 最终轮不设门槛写入。涨跌停池/统计/天梯/席位明细获取失败时只降级对应模块，不阻塞龙虎榜主体。
- **本地调试**：`python scripts/gen_longhu_mock.py` 生成 `public/longhu/mock.json` + `mock-history.json`（或 `npm run mock` 一并生成）→ `npm run dev` 打开 `http://127.0.0.1:5173/longhu/`；真实回补 `python scripts/fetch_longhu.py --data-dir .local-data --date 2026-12-18`（`--force` / `--dry-run` 同 ETF 脚本；`--seat-detail-top 0` 可关闭席位抽样省请求）；补历史走势/明细用 `--backfill-history 10 --backfill-detail 1`（只对缺失日期发请求，回补明细不含席位抽样/天梯，正常 cron 不带该参数）。
- **与主站联动**：龙虎榜页额外读取 `data/latest.json`（ETF），用确定性模板生成顶部「一句话复盘」（ETF 成交/预估净申购 + 龙虎榜净额/机构/游资 + 情绪 + Top N 抽样中北向现身只数，含同向净流入/净流出/背离判断），不调用 AI、不编造。

---

## 七、算法口径（全部常量在 `scripts/etf_universe.py`）

| 指标 | 口径 |
|---|---|
| 交易分钟数 | 上午 `clamp(now-09:30, 0, 120)` + 下午 `clamp(now-13:00, 0, 120)`；午休恒为 120，收盘后 240 |
| 量比 | `当日累计成交量 / (过去 5 日日均每分钟成交量 × max(已开市分钟, 1))` |
| 20 日均线 pace | `pace = 今日累计成交额 / (过去 20 个完整交易日日均成交额 × 已开市分钟 / 240)` |
| 5 分钟爆量倍数 | `δ成交额 / (20 日日均成交额 / 240 × 采样间隔分钟) ÷ 时段系数`，间隔按实际采样时间戳计算（Actions 会漂移） |
| 时段系数 | 09:30–09:35 与 13:00–13:05 ×1.8；09:35–10:00 ×1.3；14:30–15:00 ×1.2；其余 ×1.0 |
| 三级爆量分级 | `<1.5 正常 / 1.5–2.5 温和放量 / 2.5–4.0 显著爆量 / ≥4.0 极端爆量` |
| 预估净申购（估算） | `成交额 × 0.35 × [0.6×clamp(涨跌幅/2%, -1, 1) + 0.4×(2×(现价-最低)/(最高-最低)-1)]`，`source.estimator = heuristic-v1` |
| 动向雷达 0–100 | 量能强度 30（pace 分段映射）+ 爆量广度 20（按成交额加权的爆量等级）+ 资金强度 20（净流入/成交额 ±10% 映射）+ 价格动能 15（加权涨跌幅 ±1.5% 映射）+ 资金广度 15（净流入为正家数占比） |
| 雷达评级 | `<30 低迷 / 30–50 观望 / 50–70 活跃 / 70–85 爆量 / 85–100 极热` |
| 9 大宽基分组 | 沪深300 5、上证50 3、中证500 3、中证1000 4、中证A500 3、创业板 2、科创50 3、中证2000 1、上证指数 1（共 25 只） |

修改 ETF 清单、分组、阈值或评分权重只需要编辑 `scripts/etf_universe.py`（前端用于图表着色的爆量阈值在 `src/utils/theme.ts` 的 `SURGE_THRESHOLDS`，需同步）。

**25 只 ETF 清单**见 `scripts/etf_universe.py`；参考视频截图文字模糊，清单按「同组最主流、规模最大」拟定，可先用 `python scripts/probe_api.py` 校验代码与官方名称，再按需替换。

---

## 八、已知限制与排查

| 现象 | 原因 / 处理 |
|---|---|
| 数据时间不是正好 5 分钟网格 | GitHub Actions 定时任务最低 5 分钟粒度且高峰期会排队延迟 5–20 分钟，偶发跳过；图表以实际采样时间为准，页面超过 15 分钟未更新会显示黄色提示 |
| `✗ 认证/权限失败`（code 2001/2003） | `THS_API_KEY` 未配置、填错，或 Key 无权限；到同花顺文档站「API Key 管理」重新签发 |
| `! 今日 API 额度已用尽` | 当日配额用尽；脚本保留旧 `latest.json` 并正常退出，次日自动恢复 |
| Actions 无法访问 `fuyao.aicubes.cn` | 海外 Runner 访问国内接口偶发超时/受限；可查看 `fetch_status.json`。回退方案：在本机用 Windows 任务计划每 5 分钟运行 `python scripts/fetch_etf.py --data-dir data-branch` 并把 `data-branch` 推到 `data` 分支（前端无需改动），或改用 self-hosted runner |
| 页面一直显示「演示数据（Mock）」 | 还没有成功推送过 `data` 分支，或远端 `latest.json` 结构不合法；到 Actions 手动触发一次 `update-data` |
| 页面数据偏旧 | `raw.githubusercontent.com` 有约 5 分钟 CDN 缓存（已用 `?v=` 规避）；浏览器端每 60 秒轮询一次 |
| 首日 Sparkline 点很少 | 分时走势来自面板自己的 5 分钟采样，上线第一天只有当天采样点，之后逐日完整 |
| 交易日判断错误 | 删除 `data` 分支里的 `trading_days.json` 重新运行，或手动执行 `Run workflow` 勾选 `force` 刷新 |
| 页脚访问计数器不显示 | 计数器由第三方「不蒜子」（`busuanzi.ibruce.info`）按域名统计，需要浏览器可访问外网；第三方不可用/超时时自动隐藏，不影响页面其它功能；`localhost` 开发环境不发送请求 |
| 想改页脚计数器的起始数字 | 修改 `src/hooks/useVisitCounter.ts` 中的 `VISIT_COUNTER_BASE`（展示值 = 基数 + 不蒜子真实值；全设为 0 即显示真实访问量），改完重新部署 |
| 龙虎榜页一直显示「演示数据（Mock）」 | `data` 分支还没有 `longhu.json`；到 Actions 手动触发一次 `update-longhu`（可填 `date=2026-12-18` 回补某个交易日，或 `force=true` 调试） |
| 龙虎榜 16:00 / 17:30 没有更新 | 早轮全部榜标的数 `< 20` 时判定“数据未发布完整”并保留旧快照，等 19:00 最终轮写入；可看 `data` 分支 `longhu_status.json` 的 `message` 与 `lastAttemptAt`，或到 Actions 查看 `update-longhu` 运行日志 |
| 龙虎榜页没有情绪条 / 封板质量徽章 | 旧版 `longhu.json` 或当轮涨跌停池/统计接口失败（脚本会降级、不阻塞主体）；重新触发 `update-longhu`，确认 `longhu.json` 含 `sentiment` 与 `limitBoard`；池接口需 `date_ms`（上海零点毫秒） |
| 龙虎榜页没有近 10 日走势 / 交易日切换 | `data` 分支还没有 `longhu_history.json` 或 `longhu/<date>.json`；本地执行 `python scripts/fetch_longhu.py --data-dir data-branch --date <交易日> --backfill-history 10 --backfill-detail 1` 后推送 `data` 分支（日常 cron 会逐日自动追加走势与明细，明细保留 5 日） |
| 龙虎榜页看不到「排除可转债」效果 | 可转债按 `ticker` 11/12 开头判定（如 113712 圣晖转债）；开启后指标卡用 `summaryExBond`、席位用 `buyingExBond/stockCountExBond`，仅含转债的席位会隐藏 |
| 龙虎榜页没有北向徽章 / 买卖前五席位 | 仅对全部榜 \|净额\| Top N（默认 20，排除可转债）抽样抓 `dragon-tiger-stock-institution`（每只 1 请求）；旧版 `longhu.json`、`--seat-detail-top 0` 或历史归档（`longhu/<date>.json`）没有该字段；重新触发 `update-longhu` 即可补齐 |
| 龙虎榜页没有连板天梯面板 | `limit-up-ladder` 获取失败或旧版 `longhu.json` 无 `ladder` 字段；历史归档不含天梯；重新触发 `update-longhu` 即可 |
| “北向”是什么口径 | 页面「北向」仅表示个股买卖前五席位出现「深股通专用 / 沪股通专用」（Top N 抽样、无单席位金额），**不是**全市场北向净流入；开放 API 不提供北向净流入数据 |

**数据说明**：`latest.json` 中带 `isMock: true` 表示随站点打包的演示数据；真实数据 `isMock: false`，`source: "ths-fuyao"`。`预估净申购` 为估算模型结果，**不是**官方申赎数据；官方净流入/分时接口目前仅同花顺 AI 客户端提供。

---

## 九、免责声明

本项目仅用于个人学习与技术研究，不构成任何投资建议。行情数据来自同花顺开放 API，请遵守其服务条款与频率限制；公开仓库中的 `data` 分支只包含公开行情指标，请勿在其中存放个人持仓等隐私信息。

