/** latest.json（schema v1）的类型定义，与 scripts/fetch_etf.py、scripts/gen_mock.py 输出保持一致 */

export type MarketStatus = 'pre_open' | 'trading' | 'lunch_break' | 'closed' | 'non_trading';

/** 爆量等级：0 正常 / 1 温和放量 / 2 显著爆量 / 3 极端爆量 */
export type SurgeLevel = 0 | 1 | 2 | 3;

export interface RadarComponents {
  volumeStrength: number;
  burstBreadth: number;
  flowIntensity: number;
  priceMomentum: number;
  flowBreadth: number;
}

export interface RadarInfo {
  score: number;
  level: string;
  components: RadarComponents;
}

export interface ShIndexInfo {
  code: string;
  name: string;
  last: number | null;
  pct: number | null;
}

export interface MarketSummary {
  shIndex: ShIndexInfo;
  /** 25 只 ETF 今日累计成交额（亿元） */
  totalTurnover: number;
  /** 25 只 ETF 今日预估净申购合计（亿元，估算模型） */
  totalEstNetInflow: number;
  /** 25 只 ETF 过去 20 个交易日日均成交额合计（亿元） */
  avg20TotalTurnover: number;
  /** 量能倍数 pace = 今日成交额节奏 / 20 日均节奏 */
  paceRatio: number;
  upCount: number;
  downCount: number;
  flatCount?: number;
  surgeCount: number;
  elapsedMinutes: number;
  totalMinutes: number;
}

export interface BroadGroupStat {
  key: string;
  name: string;
  etfCount: number;
  turnover: number;
  avg20Turnover: number;
  shareTurnover: number;
  estNetInflow: number;
  /** 净流入占全体净流入绝对值之和的带符号比例 */
  shareNetInflow: number;
  weightedPct: number;
  paceRatio: number;
  surgeCount: number;
  upCount?: number;
  downCount?: number;
}

export interface IntradaySample {
  /** 采样时间 HH:MM */
  t: string;
  /** 该采样区间成交额增量（亿元） */
  turnoverDelta: number;
  /** 20 日均线对应的同区间成交额（亿元） */
  avg20Delta: number;
  /** 爆量倍数（已除以时段系数） */
  burstRatio: number;
  /** 今日累计成交额（亿元） */
  cumTurnover: number;
  /** 20 日均线节奏对应的累计成交额（亿元） */
  expectedCum: number;
  /** 该时点雷达评分 */
  radarScore: number;
}

export interface IntradaySeries {
  samples: IntradaySample[];
}

export interface EtfItem {
  code: string;
  thscode: string;
  name: string;
  groupKey: string;
  groupName: string;
  last: number;
  /** 涨跌幅（%） */
  pct: number;
  /** 今日累计成交额（亿元） */
  turnover: number;
  /** 占 25 只总成交额比例 */
  turnoverShare: number;
  /** 过去 20 日日均成交额（亿元） */
  avg20Turnover: number;
  /** 当日量能倍数（相对 20 日均节奏） */
  paceRatio: number;
  /** 量比（同花顺口径：相对过去 5 日日均每分钟成交量） */
  volumeRatio: number;
  /** 日内最大爆量倍数（已按 20 日均线 & 时段系数调整） */
  burstRatio: number;
  surgeLevel: SurgeLevel;
  surgeLabel: string;
  /** 预估净申购（亿元，估算模型） */
  estNetInflow: number;
  /** 当日分时价格采样（用于迷你走势图） */
  sparkline: number[];
}

export interface LatestData {
  schemaVersion: number;
  generatedAt: string;
  tradingDate: string;
  marketStatus: MarketStatus;
  isMock: boolean;
  source: string;
  estimator?: string;
  notes?: string;
  radar: RadarInfo;
  marketSummary: MarketSummary;
  broadGroupStats: BroadGroupStat[];
  intradaySeries: IntradaySeries;
  etfList: EtfItem[];
}
