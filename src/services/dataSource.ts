import type { LatestData } from '../types/etf';

/**
 * 数据加载层：
 * - 构建时注入 VITE_DATA_BASE_URL 后，优先读取远端 data 分支的 latest.json
 *   （GitHub Actions 每 5 分钟更新：https://raw.githubusercontent.com/<owner>/<repo>/data/latest.json）
 * - 远端不可用 / 未配置时，回退到随站点打包的 public/data/latest.json（Mock 演示数据）
 * - 通过 ?v=时间戳 与 cache: 'no-store' 规避 CDN 缓存
 */

const REMOTE_BASE = (import.meta.env.VITE_DATA_BASE_URL ?? '').trim().replace(/\/+$/, '');
const LOCAL_URL = `${import.meta.env.BASE_URL}data/latest.json`;

export type DataOrigin = 'remote' | 'mock';

export interface LoadedData {
  data: LatestData;
  origin: DataOrigin;
}

function isValidLatest(data: unknown): data is LatestData {
  if (!data || typeof data !== 'object') return false;
  const d = data as Partial<LatestData>;
  return (
    d.schemaVersion === 1 &&
    typeof d.generatedAt === 'string' &&
    typeof d.radar === 'object' &&
    d.radar !== null &&
    typeof d.marketSummary === 'object' &&
    d.marketSummary !== null &&
    Array.isArray(d.broadGroupStats) &&
    Array.isArray(d.etfList) &&
    typeof d.intradaySeries === 'object' &&
    d.intradaySeries !== null &&
    Array.isArray(d.intradaySeries.samples)
  );
}

async function fetchJson(url: string, signal?: AbortSignal): Promise<unknown> {
  const res = await fetch(url, { cache: 'no-store', signal });
  if (!res.ok) throw new Error(`HTTP ${res.status} @ ${url}`);
  return res.json();
}

export function isRemoteConfigured(): boolean {
  return REMOTE_BASE.length > 0;
}

export async function loadLatest(signal?: AbortSignal): Promise<LoadedData> {
  const stamp = Date.now();

  if (REMOTE_BASE) {
    try {
      const remote = await fetchJson(`${REMOTE_BASE}/latest.json?v=${stamp}`, signal);
      if (isValidLatest(remote)) {
        return { data: remote, origin: 'remote' };
      }
      console.warn('[dataSource] 远端 latest.json 结构不合法，回退本地 Mock 数据');
    } catch (err) {
      if ((err as Error).name === 'AbortError') throw err;
      console.warn('[dataSource] 远端数据加载失败，回退本地 Mock 数据：', err);
    }
  }

  const local = await fetchJson(`${LOCAL_URL}?v=${stamp}`, signal);
  if (!isValidLatest(local)) {
    throw new Error('本地数据结构不合法（缺少 schemaVersion / etfList 等字段）');
  }
  // 保留数据自身的 isMock 标记：站点内置 Mock 为 true；本地联调放入真实数据时保持 false
  return { data: local, origin: 'mock' };
}
