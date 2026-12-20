import { useMemo } from 'react';
import { Eye, Loader2, TriangleAlert } from 'lucide-react';
import BroadIndexDonut from './components/BroadIndexDonut';
import EtfRankingTable from './components/EtfRankingTable';
import GroupCards from './components/GroupCards';
import HeaderBar from './components/HeaderBar';
import RadarGauge from './components/RadarGauge';
import SummaryCards from './components/SummaryCards';
import VolumeSurgeChart from './components/VolumeSurgeChart';
import { useLatestData } from './hooks/useLatestData';
import { useVisitCounter } from './hooks/useVisitCounter';

function LoadingScreen() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50">
      <div className="flex flex-col items-center gap-3 text-ink-500">
        <Loader2 size={26} className="animate-spin text-rose-500" />
        <span className="text-sm">正在加载宽基 ETF 监控数据…</span>
      </div>
    </div>
  );
}

function ErrorScreen({ error, onRetry }: { error: string | null; onRetry: () => void }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <div className="card flex max-w-md flex-col items-center gap-3 text-center">
        <TriangleAlert size={24} className="text-amber-500" />
        <div className="text-sm font-medium text-ink-900">数据加载失败</div>
        <div className="break-all text-xs text-ink-500">{error ?? '未知错误'}</div>
        <button
          type="button"
          onClick={onRetry}
          className="rounded-lg bg-rose-600 px-4 py-1.5 text-xs font-medium text-white transition-colors hover:bg-rose-700"
        >
          重新加载
        </button>
      </div>
    </div>
  );
}

export default function App() {
  const { data, loading, refreshing, error, refresh } = useLatestData();
  const visit = useVisitCounter();

  // 交易时段内数据超过 15 分钟未更新 → 提示可能非最新
  const stale = useMemo(() => {
    if (!data || data.isMock) return false;
    const generated = new Date(data.generatedAt).getTime();
    if (Number.isNaN(generated)) return false;
    const inSession = data.marketStatus === 'trading' || data.marketStatus === 'lunch_break';
    return inSession && Date.now() - generated > 15 * 60 * 1000;
  }, [data]);

  if (loading && !data) return <LoadingScreen />;
  if (!data) return <ErrorScreen error={error} onRetry={refresh} />;

  const groupOptions = data.broadGroupStats.map((g) => ({ key: g.key, name: g.name }));

  return (
    <div className="min-h-screen bg-gradient-to-b from-slate-50 to-slate-100/70">
      <div className="mx-auto max-w-[1480px] space-y-4 px-3 py-4 sm:px-4 lg:px-6 lg:py-6">
        <HeaderBar data={data} stale={stale} refreshing={refreshing} onRefresh={refresh} />

        {error && (
          <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
            <TriangleAlert size={14} className="mt-0.5 shrink-0" />
            <span>刷新失败，当前展示上次成功加载的数据：{error}</span>
          </div>
        )}

        <main className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <section className="order-1 min-w-0 lg:order-none lg:col-span-4">
            <RadarGauge radar={data.radar} />
          </section>
          <section className="order-2 min-w-0 lg:order-none lg:col-span-8">
            <SummaryCards summary={data.marketSummary} etfCount={data.etfList.length} />
          </section>
          <section className="order-3 min-w-0 lg:order-none lg:col-span-7">
            <VolumeSurgeChart samples={data.intradaySeries.samples} />
          </section>
          <section className="order-4 min-w-0 lg:order-none lg:col-span-5">
            <BroadIndexDonut
              groups={data.broadGroupStats}
              totalTurnover={data.marketSummary.totalTurnover}
              totalEstNetInflow={data.marketSummary.totalEstNetInflow}
            />
          </section>
          <section className="order-5 min-w-0 lg:order-none lg:col-span-12">
            <EtfRankingTable etfs={data.etfList} groups={groupOptions} />
          </section>
          <section className="order-6 min-w-0 lg:order-none lg:col-span-12">
            <GroupCards groups={data.broadGroupStats} />
          </section>
        </main>

        <footer className="px-2 pb-2 text-center text-[11px] leading-relaxed text-ink-400">
          <div>
            数据来源：同花顺金融数据 API（场内基金行情快照 + 长期历史日线）· 交易时段每 5
            分钟由 GitHub Actions 抓取并写入最新快照 · 预估净申购为估算模型，非官方申赎数据 ·
            本页面仅用于个人学习与研究，不构成任何投资建议
          </div>
          <div className="mt-2">
            <a
              href="./longhu/"
              className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium text-rose-600 transition-colors hover:bg-rose-50 hover:text-rose-700"
            >
              龙虎榜机构与游资观察 →
            </a>
          </div>
          {visit.sitePv !== null && (
            <div className="mt-2 flex flex-wrap items-center justify-center gap-x-1.5 gap-y-1 text-[11px] text-ink-400">
              <Eye size={12} className="text-ink-300" />
              <span>本站总访问</span>
              <span className="tabular font-medium text-ink-500">
                {visit.sitePv.toLocaleString('zh-CN')}
              </span>
              <span>次</span>
              <span className="mx-1 text-ink-300">·</span>
              <span>访客</span>
              <span className="tabular font-medium text-ink-500">
                {(visit.siteUv ?? 0).toLocaleString('zh-CN')}
              </span>
              <span>人</span>
              {visit.pagePv !== null && (
                <>
                  <span className="mx-1 text-ink-300">·</span>
                  <span>本页访问</span>
                  <span className="tabular font-medium text-ink-500">
                    {visit.pagePv.toLocaleString('zh-CN')}
                  </span>
                  <span>次</span>
                </>
              )}
            </div>
          )}
        </footer>
      </div>
    </div>
  );
}
