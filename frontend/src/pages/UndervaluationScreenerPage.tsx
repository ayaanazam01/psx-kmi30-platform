import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ArrowDownUp } from 'lucide-react';
import {
  apiUrl,
  classificationBadge,
  endpoints,
  fmtNum,
  fmtPKR,
  fmtPct,
  fmtUpsidePct,
  sortNullLast,
  type ScreenerRow,
} from '../api/client';
import { QualityStatusBadge } from '../components/ValuationComponents';

const PILLAR_LABELS: Record<string, string> = {
  cash_flow_score: 'Cash Flow',
  growth_score: 'Growth',
  value_score: 'Value',
  quality_score: 'Quality',
  momentum_score: 'Momentum',
  balance_sheet_score: 'Balance Sheet',
  dividend_score: 'Dividend',
  low_volatility_score: 'Low Vol',
};

type SortKey =
  | 'composite_score'
  | 'fair_value'
  | 'upside_pct'
  | 'margin_of_safety'
  | 'value_score'
  | 'quality_score'
  | 'piotroski_f_score';

export default function UndervaluationScreenerPage({ onSelectTicker }: { onSelectTicker: (t: string) => void }) {
  const [sector, setSector] = useState('');
  const [classification, setClassification] = useState('');
  const [shariahOnly, setShariahOnly] = useState(false);
  const [minMos, setMinMos] = useState<string>('');
  const [sortBy, setSortBy] = useState<SortKey>('composite_score');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const { data, isLoading } = useQuery({
    queryKey: ['screener', sector, classification, shariahOnly, minMos, sortBy, sortDir],
    queryFn: () =>
      endpoints.screener({
        sector: sector || undefined,
        classification: classification || undefined,
        shariah_only: shariahOnly,
        min_mos: minMos !== '' ? Number(minMos) / 100 : undefined,
        sort_by: sortBy,
        sort_dir: sortDir,
      }),
  });

  const sortedRows = useMemo(() => {
    const raw = (data?.results || []) as ScreenerRow[];
    return sortNullLast(raw, (r) => r[sortBy], sortDir);
  }, [data, sortBy, sortDir]);

  const toggleSort = (key: SortKey) => {
    if (sortBy === key) {
      setSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortBy(key);
      setSortDir('desc');
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-white">Multi-Factor Quantitative Screener</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Transparent 8-pillar scoring paired with Phase 5 verified-only fair value gating
          </p>
        </div>
        <a
          href={apiUrl('/reports/kmi30-summary/download?format=md')}
          className="text-xs font-mono px-3 py-1.5 rounded-lg bg-slate-800 text-emerald-300 border border-slate-700 hover:bg-slate-700"
        >
          Export Markdown Report
        </a>
      </div>

      {/* Active 8-Pillar Weights Bar */}
      {data?.weights && (
        <div className="bg-[#111827] border border-slate-800 rounded-xl px-4 py-2.5 flex flex-wrap items-center gap-2 text-[11px]">
          <span className="text-slate-400 font-semibold mr-1">8-Pillar Weights:</span>
          {Object.entries(data.weights as Record<string, number>).map(([k, w]) => (
            <span
              key={k}
              className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700/80 text-slate-200 font-mono"
            >
              {PILLAR_LABELS[k] ?? k}: <span className="text-emerald-300 font-semibold">{Math.round(w * 100)}%</span>
            </span>
          ))}
        </div>
      )}

      {/* Filter Bar */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center gap-3 text-xs">
        <select
          value={classification}
          onChange={(e) => setClassification(e.target.value)}
          className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
        >
          <option value="">All Valuation Classes</option>
          <option value="Potentially Undervalued">Potentially Undervalued</option>
          <option value="Approximately Fairly Valued">Approximately Fairly Valued</option>
          <option value="Potentially Overvalued">Potentially Overvalued</option>
          <option value="High Uncertainty">High Uncertainty</option>
          <option value="Insufficient Verified Data">Insufficient Verified Data</option>
        </select>

        <input
          value={sector}
          onChange={(e) => setSector(e.target.value)}
          placeholder="Sector code (e.g. CEMENT)"
          className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white font-mono w-44"
        />

        <input
          type="number"
          value={minMos}
          onChange={(e) => setMinMos(e.target.value)}
          placeholder="Min MoS % (e.g. 25)"
          className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white font-mono w-40"
        />

        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as SortKey)}
          className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
        >
          <option value="composite_score">Sort: Composite Score</option>
          <option value="fair_value">Sort: Fair Value (Null Last)</option>
          <option value="upside_pct">Sort: Upside % (Null Last)</option>
          <option value="margin_of_safety">Sort: Margin of Safety (Null Last)</option>
          <option value="value_score">Sort: Value Pillar</option>
          <option value="quality_score">Sort: Quality Pillar</option>
          <option value="piotroski_f_score">Sort: Piotroski F-Score</option>
        </select>

        <button
          onClick={() => setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'))}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 hover:bg-slate-800 font-mono"
        >
          <ArrowDownUp className="w-3.5 h-3.5 text-emerald-400" />
          {sortDir.toUpperCase()}
        </button>

        <label className="flex items-center gap-2 text-slate-300 cursor-pointer ml-auto">
          <input
            type="checkbox"
            checked={shariahOnly}
            onChange={(e) => setShariahOnly(e.target.checked)}
            className="accent-emerald-500"
          />
          Shariah Compliant Only
        </label>
      </div>

      {isLoading ? (
        <div className="p-8 text-slate-400 font-mono text-sm">Running Screener...</div>
      ) : (
        <div className="bg-[#111827] border border-slate-800 rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-slate-900/90 text-slate-400 border-b border-slate-800 text-left">
                  <th className="px-3 py-3">#</th>
                  <th className="px-3 py-3">Ticker</th>
                  <th className="px-3 py-3">Sector</th>
                  <th className="px-3 py-3">Quality Gate</th>
                  <th className="px-3 py-3 text-right cursor-pointer hover:text-white" onClick={() => toggleSort('composite_score')}>
                    Composite
                  </th>
                  <th className="px-3 py-3 text-right">Price</th>
                  <th className="px-3 py-3 text-right cursor-pointer hover:text-white" onClick={() => toggleSort('fair_value')}>
                    Fair Val {sortBy === 'fair_value' ? (sortDir === 'desc' ? '↓' : '↑') : ''}
                  </th>
                  <th className="px-3 py-3 text-right cursor-pointer hover:text-white" onClick={() => toggleSort('upside_pct')}>
                    Upside {sortBy === 'upside_pct' ? (sortDir === 'desc' ? '↓' : '↑') : ''}
                  </th>
                  <th className="px-3 py-3 text-right cursor-pointer hover:text-white" onClick={() => toggleSort('margin_of_safety')}>
                    MoS
                  </th>
                  <th className="px-3 py-3 text-right">F-Score</th>
                  <th className="px-3 py-3">Signal</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {sortedRows.map((r) => {
                  const isBlocked = r.valuation_status === 'INSUFFICIENT_VERIFIED_DATA' || r.fair_value === null;
                  const upsidePos = (r.upside_pct ?? 0) >= 0;
                  return (
                    <tr key={r.ticker} className={`hover:bg-slate-800/40 ${isBlocked ? 'opacity-75' : ''}`}>
                      <td className="px-3 py-2.5 text-slate-400">{r.kmi30_rank ?? '-'}</td>
                      <td className="px-3 py-2.5 font-bold">
                        <Link
                          to={`/valuation/${r.ticker}`}
                          onClick={() => onSelectTicker(r.ticker)}
                          className="text-emerald-300 hover:underline"
                        >
                          {r.ticker}
                        </Link>
                      </td>
                      <td className="px-3 py-2.5 font-sans text-slate-400">{r.sector_name}</td>
                      <td className="px-3 py-2.5 font-sans">
                        <QualityStatusBadge
                          status={r.valuation_status}
                          fiscalYearUsed={r.fiscal_year_used}
                          warning={r.valuation_data_warning}
                          compact
                        />
                      </td>
                      <td className="px-3 py-2.5 text-right font-bold text-white">{fmtNum(r.composite_score, 1)}</td>
                      <td className="px-3 py-2.5 text-right text-slate-300">{fmtNum(r.price_pkr)}</td>
                      <td className={`px-3 py-2.5 text-right ${isBlocked ? 'text-rose-300/80' : 'text-white font-semibold'}`}>
                        {isBlocked ? 'Withheld' : fmtPKR(r.fair_value)}
                      </td>
                      <td className={`px-3 py-2.5 text-right ${isBlocked ? 'text-slate-500' : upsidePos ? 'text-emerald-300' : 'text-rose-300'}`}>
                        {isBlocked ? '—' : fmtUpsidePct(r.upside_pct)}
                      </td>
                      <td className="px-3 py-2.5 text-right text-slate-300">
                        {isBlocked ? '—' : fmtPct(r.margin_of_safety)}
                      </td>
                      <td className="px-3 py-2.5 text-right">{r.piotroski_f_score ?? '-'}</td>
                      <td className="px-3 py-2.5 font-sans">
                        <span className={`px-2 py-0.5 text-[10px] rounded border ${classificationBadge(r.classification)}`}>
                          {r.classification}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
