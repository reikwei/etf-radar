import { useEffect, useState } from 'react';

/**
 * 页脚访问计数器（数据来自第三方「不蒜子」 busuanzi.ibruce.info）。
 *
 * 为什么不用官方 busuanzi.pure.mini.js：它直接按 id 写 DOM，而本页是 React SPA，
 * 首屏先渲染 Loading、数据返回后才挂载页脚，脚本回调常早于页脚出现导致数字填不进去。
 * 这里在组件挂载后自行发起 JSONP 请求，把结果存入 React state 渲染；失败/超时静默隐藏。
 */

const ENDPOINT = 'https://busuanzi.ibruce.info/busuanzi?jsonpCallback=';
const TIMEOUT_MS = 6000;

export interface VisitCounter {
  /** 站点总访问量（PV） */
  sitePv: number | null;
  /** 站点访客数（UV） */
  siteUv: number | null;
  /** 当前页面访问量（PV） */
  pagePv: number | null;
  /** 请求已结束（成功或失败） */
  ready: boolean;
}

interface BusuanziPayload {
  site_pv?: number;
  site_uv?: number;
  page_pv?: number;
}

function isLocalDevHost(): boolean {
  if (typeof window === 'undefined') return true;
  const host = window.location.hostname;
  return host === 'localhost' || host === '127.0.0.1' || host === '::1' || host === '';
}

export function useVisitCounter(): VisitCounter {
  const [state, setState] = useState<VisitCounter>({
    sitePv: null,
    siteUv: null,
    pagePv: null,
    ready: false,
  });

  useEffect(() => {
    // 本地开发不请求第三方，避免把 localhost 计入线上统计
    if (isLocalDevHost()) {
      setState((prev) => ({ ...prev, ready: true }));
      return;
    }

    let cancelled = false;
    let timer: number | undefined;
    const callbackName = `__bsz_counter_${Date.now()}_${Math.floor(Math.random() * 1e6)}`;

    const cleanup = () => {
      if (timer) {
        window.clearTimeout(timer);
        timer = undefined;
      }
      const holder = window as unknown as Record<string, unknown>;
      try {
        delete holder[callbackName];
      } catch {
        /* ignore */
      }
      const el = document.getElementById(callbackName);
      if (el && el.parentNode) el.parentNode.removeChild(el);
    };

    (window as unknown as Record<string, unknown>)[callbackName] = (raw: unknown) => {
      if (cancelled) return;
      const data = (raw ?? {}) as BusuanziPayload;
      const toNumber = (v: unknown): number | null =>
        typeof v === 'number' && Number.isFinite(v) ? v : null;
      setState({
        sitePv: toNumber(data.site_pv),
        siteUv: toNumber(data.site_uv),
        pagePv: toNumber(data.page_pv),
        ready: true,
      });
      cleanup();
    };

    const script = document.createElement('script');
    script.id = callbackName;
    script.async = true;
    script.defer = true;
    // 与官方脚本一致：带上完整 Referer（busuanzi 按站点域名归组统计）
    script.referrerPolicy = 'no-referrer-when-downgrade';
    script.src = `${ENDPOINT}${callbackName}`;
    script.onerror = () => {
      if (cancelled) return;
      setState((prev) => ({ ...prev, ready: true }));
      cleanup();
    };
    document.head.appendChild(script);

    timer = window.setTimeout(() => {
      if (cancelled) return;
      setState((prev) => (prev.ready ? prev : { ...prev, ready: true }));
      cleanup();
    }, TIMEOUT_MS);

    return () => {
      cancelled = true;
      cleanup();
    };
  }, []);

  return state;
}
