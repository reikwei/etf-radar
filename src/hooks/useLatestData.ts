import { useCallback, useEffect, useRef, useState } from 'react';
import { loadLatest, type DataOrigin } from '../services/dataSource';
import type { LatestData } from '../types/etf';

/** 轮询间隔：数据每 5 分钟更新一次，前端 60s 拉取一次足够 */
const POLL_INTERVAL_MS = 60_000;

interface State {
  data: LatestData | null;
  origin: DataOrigin | null;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  lastLoadedAt: number | null;
}

export interface LatestDataHook extends State {
  refresh: () => void;
}

export function useLatestData(): LatestDataHook {
  const [state, setState] = useState<State>({
    data: null,
    origin: null,
    loading: true,
    refreshing: false,
    error: null,
    lastLoadedAt: null,
  });
  const abortRef = useRef<AbortController | null>(null);

  const fetchData = useCallback(async (mode: 'initial' | 'refresh') => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setState((prev) => ({
      ...prev,
      loading: mode === 'initial' && !prev.data,
      refreshing: mode === 'refresh',
      error: null,
    }));

    try {
      const { data, origin } = await loadLatest(controller.signal);
      setState((prev) => ({
        ...prev,
        data,
        origin,
        loading: false,
        refreshing: false,
        error: null,
        lastLoadedAt: Date.now(),
      }));
    } catch (err) {
      if ((err as Error).name === 'AbortError') return;
      setState((prev) => ({
        ...prev,
        loading: false,
        refreshing: false,
        error: (err as Error).message || '数据加载失败',
      }));
    }
  }, []);

  useEffect(() => {
    void fetchData('initial');
    return () => abortRef.current?.abort();
  }, [fetchData]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void fetchData('refresh');
    }, POLL_INTERVAL_MS);
    const onVisibilityChange = () => {
      if (document.visibilityState === 'visible') void fetchData('refresh');
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisibilityChange);
    };
  }, [fetchData]);

  const refresh = useCallback(() => {
    void fetchData('refresh');
  }, [fetchData]);

  return { ...state, refresh };
}
