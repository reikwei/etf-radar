"""宽基 ETF 资金监控面板 —— 标的清单与可调参数（单一配置源）。

所有阈值、权重、评分区间都集中在本文件，微调口径只需修改这里。
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# 同花顺金融数据 API
# ---------------------------------------------------------------------------
API_BASE_URL = "https://fuyao.aicubes.cn"

# ---------------------------------------------------------------------------
# 9 大宽基分组
# ---------------------------------------------------------------------------
GROUPS = [
    {"key": "hs300", "name": "沪深300"},
    {"key": "sse50", "name": "上证50"},
    {"key": "csi500", "name": "中证500"},
    {"key": "csi1000", "name": "中证1000"},
    {"key": "csi_a500", "name": "中证A500"},
    {"key": "chinext", "name": "创业板"},
    {"key": "star50", "name": "科创50"},
    {"key": "csi2000", "name": "中证2000"},
    {"key": "sse_index", "name": "上证指数"},
]
GROUP_NAME_BY_KEY = {g["key"]: g["name"] for g in GROUPS}
GROUP_ORDER = {g["key"]: i for i, g in enumerate(GROUPS)}

# ---------------------------------------------------------------------------
# 25 只核心宽基 ETF（9 大宽基分组）
# 说明：参考截图文字模糊，此清单为按“同组最主流、规模最大”拟定的草案，
#       由 scripts/probe_api.py 通过 /api/meta/tickers/search 校验代码与名称。
# ---------------------------------------------------------------------------
ETF_UNIVERSE = [
    # 沪深300（5）
    {"thscode": "510300.SH", "code": "510300", "name": "沪深300ETF华泰柏瑞", "group_key": "hs300"},
    {"thscode": "510310.SH", "code": "510310", "name": "沪深300ETF易方达", "group_key": "hs300"},
    {"thscode": "510330.SH", "code": "510330", "name": "沪深300ETF华夏", "group_key": "hs300"},
    {"thscode": "159919.SZ", "code": "159919", "name": "沪深300ETF嘉实", "group_key": "hs300"},
    {"thscode": "510350.SH", "code": "510350", "name": "沪深300ETF工银", "group_key": "hs300"},
    # 上证50（3）
    {"thscode": "510050.SH", "code": "510050", "name": "上证50ETF华夏", "group_key": "sse50"},
    {"thscode": "510100.SH", "code": "510100", "name": "上证50ETF易方达", "group_key": "sse50"},
    {"thscode": "510710.SH", "code": "510710", "name": "上证50ETF博时", "group_key": "sse50"},
    # 中证500（3）
    {"thscode": "510500.SH", "code": "510500", "name": "中证500ETF南方", "group_key": "csi500"},
    {"thscode": "512500.SH", "code": "512500", "name": "中证500ETF华夏", "group_key": "csi500"},
    {"thscode": "159922.SZ", "code": "159922", "name": "中证500ETF嘉实", "group_key": "csi500"},
    # 中证1000（4）
    {"thscode": "512100.SH", "code": "512100", "name": "中证1000ETF南方", "group_key": "csi1000"},
    {"thscode": "159845.SZ", "code": "159845", "name": "中证1000ETF华夏", "group_key": "csi1000"},
    {"thscode": "560010.SH", "code": "560010", "name": "中证1000ETF广发", "group_key": "csi1000"},
    {"thscode": "159629.SZ", "code": "159629", "name": "中证1000ETF富国", "group_key": "csi1000"},
    # 中证A500（3）
    {"thscode": "159338.SZ", "code": "159338", "name": "中证A500ETF国泰", "group_key": "csi_a500"},
    {"thscode": "159339.SZ", "code": "159339", "name": "A500ETF银华", "group_key": "csi_a500"},
    {"thscode": "563360.SH", "code": "563360", "name": "A500ETF华泰柏瑞", "group_key": "csi_a500"},
    # 创业板（2）
    {"thscode": "159915.SZ", "code": "159915", "name": "创业板ETF易方达", "group_key": "chinext"},
    {"thscode": "159949.SZ", "code": "159949", "name": "创业板50ETF华安", "group_key": "chinext"},
    # 科创50（3）
    {"thscode": "588000.SH", "code": "588000", "name": "科创50ETF华夏", "group_key": "star50"},
    {"thscode": "588080.SH", "code": "588080", "name": "科创50ETF易方达", "group_key": "star50"},
    {"thscode": "588050.SH", "code": "588050", "name": "科创50ETF工银", "group_key": "star50"},
    # 中证2000（1）
    {"thscode": "562660.SH", "code": "562660", "name": "中证2000ETF华夏", "group_key": "csi2000"},
    # 上证指数（1）
    {"thscode": "510210.SH", "code": "510210", "name": "上证指数ETF富国", "group_key": "sse_index"},
]

ETF_BY_THSCODE = {e["thscode"]: e for e in ETF_UNIVERSE}
ALL_THSCODES = [e["thscode"] for e in ETF_UNIVERSE]

# 顶部状态栏展示的指数
SH_INDEX_THSCODE = "000001.SH"
SH_INDEX_NAME = "上证指数"

# ---------------------------------------------------------------------------
# 交易时段（Asia/Shanghai）
# ---------------------------------------------------------------------------
MORNING_START = (9, 30)
MORNING_END = (11, 30)
AFTERNOON_START = (13, 0)
AFTERNOON_END = (15, 0)
TOTAL_TRADING_MINUTES = 240
SESSION_BUFFER_END_MINUTES = 30  # 15:00 后 30 分钟内仍允许收盘快照（容忍 Actions 定时延迟 5–20 分钟）

# ---------------------------------------------------------------------------
# 三级异常爆量检测
#   adjusted_burst = burstRatio / windowFactor
#   分级：正常 <1.5 / 温和放量 1.5-2.5 / 显著爆量 2.5-4.0 / 极端爆量 >=4.0
# ---------------------------------------------------------------------------
SURGE_THRESHOLDS = {"mild": 1.5, "significant": 2.5, "extreme": 4.0}
SURGE_LABELS = {0: "正常", 1: "温和放量", 2: "显著爆量", 3: "极端爆量"}
SURGE_LEVEL_WEIGHT = {0: 0.0, 1: 0.35, 2: 0.7, 3: 1.0}

# 时段系数：(起始 HHMM, 结束 HHMM（不含）, 系数)
SURGE_WINDOW_FACTORS = [
    (930, 935, 1.8),    # 开盘首 5 分钟
    (935, 1000, 1.3),   # 开盘 30 分钟
    (1300, 1305, 1.8),  # 午后开盘首 5 分钟
    (1430, 1500, 1.2),  # 尾盘
]
SURGE_DEFAULT_WINDOW_FACTOR = 1.0

# ---------------------------------------------------------------------------
# 动向雷达评分（0-100）
# ---------------------------------------------------------------------------
RADAR_WEIGHTS = {
    "volume_strength": 30,  # 量能强度：总 paceRatio
    "burst_breadth": 20,    # 爆量广度：按成交额加权的爆量等级
    "flow_intensity": 20,   # 资金强度：总预估净流入 / 总成交额
    "price_momentum": 15,   # 价格动能：成交额加权平均涨跌幅
    "flow_breadth": 15,     # 资金广度：净流入为正的 ETF 家数占比
}

# 评级区间（上限，含），按顺序匹配
RADAR_LEVEL_RANGES = [
    {"max": 30, "label": "低迷"},
    {"max": 50, "label": "观望"},
    {"max": 70, "label": "活跃"},
    {"max": 85, "label": "爆量"},
    {"max": 100, "label": "极热"},
]

# paceRatio -> [0,1] 分段线性映射
VOLUME_STRENGTH_CURVE = [(0.7, 0.0), (1.0, 0.3), (1.5, 0.6), (2.5, 0.9), (3.5, 1.0)]
FLOW_INTENSITY_BOUNDS = 0.10   # +-10% -> [0,1]
PRICE_MOMENTUM_BOUNDS = 1.5    # +-1.5% -> [0,1]

# ---------------------------------------------------------------------------
# 预估净申购模型（heuristic，非官方申赎数据）
#   estNet = turnover * COEF * (PRICE_W * clamp(pct/2%, -1, 1)
#                               + POSITION_W * (2*(last-low)/(high-low) - 1))
# ---------------------------------------------------------------------------
ESTIMATOR_ID = "heuristic-v1"
NET_INFLOW_COEF = 0.35
NET_INFLOW_PRICE_WEIGHT = 0.6
NET_INFLOW_POSITION_WEIGHT = 0.4
NET_INFLOW_PCT_FULL_SCALE = 2.0  # 涨跌幅达到 2% 时方向项取满

# ---------------------------------------------------------------------------
# 历史与缓存窗口
# ---------------------------------------------------------------------------
HISTORY_DAYS = 20             # 20 日均线窗口
VOLUME_RATIO_DAYS = 5         # 量比用的过去 5 日日均量
HISTORY_FETCH_CALENDAR_DAYS = 60  # 拉历史时向前取的自然日跨度
HISTORY_CHUNK_SIZE = 10       # /api/fund/market/historical-batch 单次最多 10 个
SNAPSHOT_CHUNK_SIZE = 100     # /api/fund/market/snapshot 单次最多 100 个
INTRADAY_RETENTION_DAYS = 10  # intraday/ 采样文件保留的交易日数

# ---------------------------------------------------------------------------
# 龙虎榜（机构与游资观察）—— 页面 etf.lq.hk/longhu/，盘后 16:00 / 17:30 / 19:00 三轮抓取
# ---------------------------------------------------------------------------
LONGHU_API_PATH = "/api/a-share/special-data/dragon-tiger-list"
LONGHU_BOARD_TYPES = ("all", "org", "hot_money")  # 全部榜 / 机构榜 / 游资榜
LONGHU_DEFAULT_DATE_CUTOFF_HOUR = 16  # 交易日 16:00 之后才允许抓取“当日”龙虎榜
LONGHU_FINAL_RUN_HOUR = 19            # 19:00 及以后视为最终轮，不再设“未就绪”阈值
LONGHU_EARLY_MIN_STOCK_COUNT = 20     # 16:00/17:30 早轮：全部榜去重股票数低于该值视为未发布完整，不覆盖旧快照
LONGHU_ALLOWED_RANGE_DAYS = (1, 3, 10)  # 真实数据里除 1/3 日榜外还会出现 10 日榜（去重取最小值）
LONGHU_HISTORY_DAYS = 10              # 近 N 日净额走势（longhu_history.json）
LONGHU_DETAIL_KEEP_DAYS = 5           # 保留最近 N 个交易日的完整明细归档 longhu/<date>.json
LONGHU_POOL_PAGE_SIZE = 200           # 涨跌停/炸板池单页上限（接口最大 200）
LONGHU_SEAT_DETAIL_TOP_N = 20         # 买卖前五席位明细抽样：按 |净额| 取前 N 只（每只 1 请求；0 表示关闭）
LONGHU_SEAT_DETAIL_SLEEP_SEC = 0.12   # 席位明细逐只请求间隔（降低触发秒限额概率）
