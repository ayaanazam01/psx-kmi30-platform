/* Market Overview, Constituent Explorer & Multi-Factor Screener Pages */

import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Bar, BarChart, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ArrowUpRight, Layers, ShieldCheck, TrendingUp, Activity, Search, ArrowDownUp } from 'lucide-react';
import { classificationBadge, classificationLabel, endpoints, fmtNum, fmtPKRCompact, fmtPct, apiUrl, fmtPKR, fmtUpsidePct, sortNullLast, type ScreenerRow } from '../api/client';
import { useState, useMemo, Fragment } from 'react';
import { TradeReadinessBadge } from '../components/ui';

// --- MarketOverviewPage.tsx ---

const COLORS = ['#10b981', '#0ea5e9', '#6366f1', '#f59e0b', '#ec4899', '#8b5cf6', '#14b8a6', '#f43f5e'];

export function MarketOverviewPage({ onSelectTicker }: { onSelectTicker: (t: string) => void }) {
  const { data: dash, isLoading, isError } = useQuery({
    queryKey: ['dashboard'],
    queryFn: endpoints.dashboard,
  });

  if (isLoading) {
    return <div className="p-8 text-slate-400 font-mono text-sm">Loading KMI-30 Market Intelligence...</div>;
  }
  if (isError || !dash) {
    return <div className="p-8 text-rose-400 font-mono text-sm">Failed to load KMI-30 Market Intelligence. Verify API connectivity.</div>;
  }

  const distData = Object.entries(dash?.valuation_distribution || {}).map(([name, value]) => ({
    name: classificationLabel(name),
    value: Number(value),
  }));

  const sectorData = (dash?.sector_breakdown || []).slice(0, 8).map((s: any) => ({
    name: s.sector_name,
    shortName:
      s.sector_name.length > 18 ? `${s.sector_name.slice(0, 16)}…` : s.sector_name,
    mcapB: Number(((s.market_cap_pkr || 0) / 1e9).toFixed(1)),
    weight: Number((s.weight_pct || 0).toFixed(2)),
  }));

  const stmtCounts = dash?.statement_status_counts || {
    total: dash?.statements_persisted ?? 0,
    passed: null,
    warning: null,
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-white">KMI-30 Market &amp; Index Overview</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Live PSX Data Portal constituent universe, multi-model valuations, Shariah compliance, and fundamental coverage
          </p>
        </div>
        <a
          href={apiUrl('/reports/kmi30-summary/download?format=csv')}
          className="inline-flex items-center gap-1.5 text-xs font-mono px-3 py-1.5 rounded-lg bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25"
        >
          Export KMI-30 CSV <ArrowUpRight className="w-3.5 h-3.5" />
        </a>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-slate-400 text-xs">
            <span>KMI-30 Constituents</span>
            <Layers className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-bold font-mono text-white mt-2">
            {dash?.constituents_count ?? 30}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">
            Total Cap: {fmtPKRCompact(dash?.total_market_cap_pkr)}
          </div>
          <div className="text-[10px] font-mono text-slate-500 mt-0.5">
            Market Data As Of: {dash?.market_data_as_of ?? 'N/A'}
          </div>
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-slate-400 text-xs">
            <span>Shariah Compliance</span>
            <ShieldCheck className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-bold font-mono text-emerald-400 mt-2">
            {dash?.shariah_summary?.compliant ?? 0} / {dash?.constituents_count ?? 30}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">
            Flagged: {dash?.shariah_summary?.flagged ?? 0} | Unscreened: {dash?.shariah_summary?.unscreened ?? 0}
          </div>
          <div className="text-[10px] font-mono text-slate-500 mt-0.5">
            {dash?.shariah_summary?.methodology_version ?? 'KMI-30 Screen'} &middot; FY
            {dash?.shariah_summary?.latest_fiscal_year ?? '—'}
          </div>
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-slate-400 text-xs">
            <span>Valuation &amp; Decision Readiness</span>
            <TrendingUp className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-bold font-mono text-white mt-2">
            {dash?.valuation_distribution?.['Potentially Undervalued'] ?? 0}{' '}
            <span className="text-xs font-normal text-slate-400">Undervalued</span>
          </div>
          <div className="text-[11px] text-slate-300 mt-1">
            Trade-Ready (Data/Liq):{' '}
            <span className="font-mono text-emerald-300 font-semibold">
              {dash?.trade_readiness_summary?.trade_ready_count ?? 0} / {dash?.constituents_count ?? 30}
            </span>
          </div>
          <div className="text-[10px] font-mono text-slate-500 mt-0.5">
            {dash?.valuation_metadata?.methodology_version ?? 'v2.1.0'} &middot; &ge;25% MoS + Multi-Model Gate
          </div>
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="flex items-center justify-between text-slate-400 text-xs">
            <span>Financial Statements</span>
            <Activity className="w-4 h-4 text-sky-400" />
          </div>
          <div className="text-2xl font-bold font-mono text-white mt-2">
            {stmtCounts.total ?? 0}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">
            {stmtCounts.passed != null
              ? `${stmtCounts.passed} Passed | ${stmtCounts.warning ?? 0} Warnings`
              : `${fmtNum(dash?.metrics_persisted ?? 0, 0)} fundamental ratios computed`}
          </div>
          <div className="text-[10px] font-mono text-slate-500 mt-0.5">
            {fmtNum(dash?.metrics_persisted ?? 0, 0)} fundamental ratios computed
          </div>
        </div>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">Top Sectors by Market Cap (PKR Billions)</h2>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={sectorData} margin={{ top: 8, right: 12, left: 4, bottom: 28 }}>
                <XAxis
                  dataKey="shortName"
                  interval={0}
                  angle={-25}
                  textAnchor="end"
                  height={62}
                  tick={{ fill: '#94a3b8', fontSize: 10 }}
                />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 11 }} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 12 }}
                  labelFormatter={(_, payload) => payload?.[0]?.payload?.name ?? ''}
                />
                <Bar dataKey="mcapB" name="Market Cap (B PKR)" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">Valuation Signal Distribution</h2>
          <div className="h-72 flex items-center justify-center">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={distData} dataKey="value" nameKey="name" cx="50%" cy="45%" outerRadius={78} label>
                  {distData.map((_, i) => (
                    <Cell key={i} fill={COLORS[i % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 12 }} />
                <Legend
                  verticalAlign="bottom"
                  height={44}
                  wrapperStyle={{ fontSize: '11px', color: '#cbd5e1' }}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Top Ranked & Undervalued Tables */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
          <div className="flex items-center justify-between mb-1">
            <h2 className="text-sm font-semibold text-white">Top Quantitative Composite Ranked</h2>
            <Link to="/screener" className="text-xs text-emerald-400 hover:underline">
              Full Screener &rarr;
            </Link>
          </div>
          <p className="text-[11px] text-slate-400 mb-3">
            0&ndash;100 multi-factor rank (Value, Quality, Growth, Health, CF, Dividend, Momentum, Low Vol) &mdash; distinct from Margin of Safety.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-slate-400 border-b border-slate-800 text-left">
                  <th className="py-2">#</th>
                  <th className="py-2">Ticker</th>
                  <th className="py-2">Sector</th>
                  <th className="py-2 text-right">Score</th>
                  <th className="py-2 text-right">MoS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {(dash?.top_quant_ranked || []).map((c: any) => (
                  <tr key={c.ticker} className="hover:bg-slate-800/40">
                    <td className="py-2 text-slate-400">{c.kmi30_rank}</td>
                    <td className="py-2">
                      <Link
                        to={`/company/${c.ticker}`}
                        onClick={() => onSelectTicker(c.ticker)}
                        className="text-emerald-300 font-semibold hover:underline"
                      >
                        {c.ticker}
                      </Link>
                    </td>
                    <td className="py-2 font-sans text-slate-300">{c.sector_name}</td>
                    <td className="py-2 text-right text-white">{fmtNum(c.composite_score, 1)}</td>
                    <td className="py-2 text-right text-emerald-300">{fmtPct(c.margin_of_safety)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
          <div className="flex items-center justify-between mb-1">
            <h2 className="text-sm font-semibold text-white">Undervaluation Screening Candidates</h2>
            <Link to="/universe" className="text-xs text-emerald-400 hover:underline">
              Explore All 30 &rarr;
            </Link>
          </div>
          <p className="text-[11px] text-slate-400 mb-3">
            Model: {dash?.valuation_metadata?.model_type ?? 'COMPOSITE'} ({dash?.valuation_metadata?.methodology_version ?? 'v1.0.0'})
            {dash?.valuation_metadata?.latest_run_date ? ` · Run ${dash.valuation_metadata.latest_run_date.slice(0, 10)}` : ''}
            {dash?.market_data_as_of ? ` · Prices ${dash.market_data_as_of}` : ''}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-slate-400 border-b border-slate-800 text-left">
                  <th className="py-2">Ticker</th>
                  <th className="py-2 text-right">Price</th>
                  <th className="py-2 text-right">Base Fair Val</th>
                  <th className="py-2 text-right">MoS</th>
                  <th className="py-2">Methods &amp; Dispersion</th>
                  <th className="py-2 text-right">Class</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {(dash?.top_undervalued || []).length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-6 text-center font-sans text-slate-400">
                      No constituents currently meet the &ge;25% Margin of Safety &amp; quality threshold.
                    </td>
                  </tr>
                ) : (
                  (dash?.top_undervalued || []).map((c: any) => {
                    const mv = c.method_values || {};
                    const mm = c.method_mos || {};
                    const missing: string[] = c.missing_methods || [];
                    const formatMethod = (key: string, label: string) => {
                      const val = mv[key];
                      const mosVal = mm[key];
                      if (val == null || val <= 0) {
                        return `${label}: N/A (${missing.includes(key) ? 'not applicable / missing' : 'non-positive'})`;
                      }
                      return `${label}: ${fmtNum(val, 0)} (${mosVal != null ? fmtPct(mosVal) : 'N/A'})`;
                    };
                    return (
                      <tr key={c.ticker} className="hover:bg-slate-800/40 align-top">
                        <td className="py-2">
                          <Link
                            to={`/valuation/${c.ticker}`}
                            onClick={() => onSelectTicker(c.ticker)}
                            className="text-emerald-300 font-semibold hover:underline"
                          >
                            {c.ticker}
                          </Link>
                        </td>
                        <td className="py-2 text-right">{fmtNum(c.latest_price_pkr)}</td>
                        <td className="py-2 text-right text-white">{fmtNum(c.base_intrinsic_value_pkr)}</td>
                        <td className="py-2 text-right text-emerald-400">
                          {c.base_intrinsic_value_pkr != null && c.base_intrinsic_value_pkr > 0
                            ? fmtPct(c.margin_of_safety)
                            : 'N/A'}
                        </td>
                        <td className="py-2 font-sans space-y-0.5">
                          {c.sector_code === 'COMMERCIAL_BANKS' ? (
                            <>
                              <div className="text-[10px] font-mono text-slate-300">{formatMethod('RESIDUAL_INCOME', 'RIM')}</div>
                              <div className="text-[10px] font-mono text-slate-300">{formatMethod('JUSTIFIED_PB', 'Just.P/B')}</div>
                              <div className="text-[10px] font-mono text-slate-300">{formatMethod('DDM_TWO_STAGE', 'DDM')}</div>
                            </>
                          ) : (
                            <>
                              <div className="text-[10px] font-mono text-slate-300">{formatMethod('DCF_FCFF', 'DCF')}</div>
                              <div className="text-[10px] font-mono text-slate-300">{formatMethod('RELATIVE_MULTIPLES', 'Rel.Mult')}</div>
                              <div className="text-[10px] font-mono text-slate-300">{formatMethod('DDM_TWO_STAGE', 'DDM')}</div>
                            </>
                          )}
                          <div className="pt-0.5">
                            <TradeReadinessBadge status={c.trade_readiness_status} reasons={c.trade_readiness_reasons} compact />
                          </div>
                          {c.method_disagreement ? (
                            <span className="inline-block mt-0.5 px-1.5 py-0.5 text-[10px] font-mono rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                              Method Disagreement ({fmtNum(c.dispersion_ratio, 1)}x)
                            </span>
                          ) : c.dispersion_ratio != null ? (
                            <span className="inline-block mt-0.5 text-[10px] font-mono text-slate-500">
                              Spread: {fmtNum(c.dispersion_ratio, 2)}x
                            </span>
                          ) : null}
                          {missing.length > 0 && (
                            <div className="text-[10px] font-mono text-amber-400/90">
                              Missing method: {missing.join(', ')}
                            </div>
                          )}
                          {c.data_quality_score != null && c.data_quality_score < 0.75 && (
                            <div className="text-[10px] font-mono text-amber-400/90">
                              Data quality warning (DQ={fmtNum(c.data_quality_score, 2)})
                            </div>
                          )}
                        </td>
                        <td className="py-2 text-right font-sans">
                          <span className={`px-1.5 py-0.5 text-[10px] rounded border ${classificationBadge(c.classification)}`}>
                            {classificationLabel(c.classification)}
                          </span>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
          <div className="mt-3 p-2.5 rounded-lg bg-slate-900/80 border border-slate-800 text-[11px] text-slate-300">
            <div className="font-semibold text-amber-300">
              Provisional Cross-Method Agreement Diagnostic (Diagnostic Only &mdash; Not an Adopted Screening Policy)
            </div>
            <div className="text-[10px] text-slate-400 mt-0.5">
              Criteria: &ge;2 applicable methods independently &ge;25% MoS (MoS = (IV &minus; Price) / IV) AND max/min positive dispersion &le;3.0x.
            </div>
            <div className="text-[11px] font-mono text-amber-200 mt-1">
              {(dash?.provisional_agreement_diagnostic?.pass_count ?? 0) === 0
                ? 'No candidates currently pass the provisional cross-method agreement diagnostic.'
                : `Passing diagnostic (${dash.provisional_agreement_diagnostic.pass_count}): ${(dash.provisional_agreement_diagnostic.passing_tickers || []).join(', ')}`}
            </div>
            <div className="text-[10px] text-slate-500 mt-0.5">
              Model agreement is not proof of financial correctness.
            </div>
          </div>
          <p className="text-[10px] text-slate-500 mt-3 border-t border-slate-800/80 pt-2">
            Intrinsic values are model estimates, not guaranteed market prices. Results depend on data completeness and valuation assumptions. Note: Vercel serverless temporary storage (/tmp) means runtime uploads or review edits do not persist across deployments or cold starts.
          </p>
        </div>
      </div>
    </div>
  );
}

// --- ConstituentExplorerPage.tsx ---

export function ConstituentExplorerPage({ onSelectTicker }: { onSelectTicker: (t: string) => void }) {
  const [search, setSearch] = useState('');
  const [sectorFilter, setSectorFilter] = useState('ALL');
  const [readinessFilter, setReadinessFilter] = useState('ALL');

  const { data, isLoading, isError } = useQuery({
    queryKey: ['universe'],
    queryFn: endpoints.universe,
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading KMI-30 Universe...</div>;
  if (isError || !data) return <div className="p-8 text-rose-400 font-mono text-sm">Failed to load KMI-30 constituent universe.</div>;

  const list = data?.constituents || [];
  const sectors: string[] = Array.from(new Set(list.map((c: any) => c.sector_name)));

  const filtered = list.filter((c: any) => {
    const q = search.trim().toLowerCase();
    const matchesQ = !q || c.ticker.toLowerCase().includes(q) || c.name.toLowerCase().includes(q);
    const matchesSec = sectorFilter === 'ALL' || c.sector_name === sectorFilter;
    const matchesReady = readinessFilter === 'ALL' || c.trade_readiness_status === readinessFilter;
    return matchesQ && matchesSec && matchesReady;
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-white">KMI-30 Constituent Explorer</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          All {list.length} official PSX KSE-Meezan Islamic Index constituents with market prices, valuation classifications, and coverage
        </p>
      </div>

      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search ticker or company name..."
            className="w-full bg-[#111827] border border-slate-800 rounded-lg pl-9 pr-3 py-2 text-xs text-white focus:outline-none focus:border-emerald-500"
          />
        </div>
        <select
          value={sectorFilter}
          onChange={(e) => setSectorFilter(e.target.value)}
          className="bg-[#111827] border border-slate-800 rounded-lg px-3 py-2 text-xs text-white"
        >
          <option value="ALL">All Sectors</option>
          {sectors.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <select
          value={readinessFilter}
          onChange={(e) => setReadinessFilter(e.target.value)}
          className="bg-[#111827] border border-slate-800 rounded-lg px-3 py-2 text-xs text-white"
        >
          <option value="ALL">All Readiness States</option>
          <option value="TRADE_READY">TRADE_READY (Data/Liq Verified)</option>
          <option value="RESEARCH_ONLY">RESEARCH_ONLY</option>
        </select>
      </div>

      <div className="bg-[#111827] border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-slate-900/80 text-slate-400 border-b border-slate-800 text-left">
                <th className="px-4 py-3">Ticker</th>
                <th className="px-4 py-3">Company</th>
                <th className="px-4 py-3">Sector</th>
                <th className="px-4 py-3 text-right">Price</th>
                <th className="px-4 py-3 text-right">Mkt Cap</th>
                <th className="px-4 py-3 text-right">Base Fair Val</th>
                <th className="px-4 py-3 text-right">MoS</th>
                <th className="px-4 py-3">Period / Basis</th>
                <th className="px-4 py-3">Readiness</th>
                <th className="px-4 py-3">Valuation Stance</th>
                <th className="px-4 py-3 text-right">Rank</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {filtered.map((c: any) => (
                <tr key={c.ticker} className="hover:bg-slate-800/40">
                  <td className="px-4 py-2.5 font-mono font-bold">
                    <Link
                      to={`/company/${c.ticker}`}
                      onClick={() => onSelectTicker(c.ticker)}
                      className="text-emerald-300 hover:underline"
                    >
                      {c.ticker}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 text-slate-200">{c.name}</td>
                  <td className="px-4 py-2.5 text-slate-400">{c.sector_name}</td>
                  <td className="px-4 py-2.5 text-right font-mono">{fmtNum(c.latest_price_pkr)}</td>
                  <td className="px-4 py-2.5 text-right font-mono">{fmtPKRCompact(c.market_cap_pkr)}</td>
                  <td className="px-4 py-2.5 text-right font-mono text-white">
                    {fmtPKR(c.fair_value ?? c.base_intrinsic_value_pkr)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-emerald-300">
                    {c.margin_of_safety !== null && c.margin_of_safety !== undefined ? fmtPct(c.margin_of_safety) : '—'}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[10px] text-slate-300">
                    <div>{c.base_period || (c.fiscal_year_used ? `FY${c.fiscal_year_used}` : 'N/A')}</div>
                    <div className="text-slate-500">{c.basis ? c.basis.slice(0, 4) : '—'} &middot; {c.years_covered?.length ?? 0}y</div>
                  </td>
                  <td className="px-4 py-2.5">
                    <TradeReadinessBadge status={c.trade_readiness_status} reasons={c.trade_readiness_reasons} compact />
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={`px-2 py-0.5 text-[10px] rounded border ${classificationBadge(c.classification)}`}>
                      {c.classification}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono">
                    {c.kmi30_rank ? `#${c.kmi30_rank}` : 'N/A'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

// --- UndervaluationScreenerPage.tsx ---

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

export function UndervaluationScreenerPage({ onSelectTicker }: { onSelectTicker: (t: string) => void }) {
  const [sector, setSector] = useState('');
  const [classification, setClassification] = useState('');
  const [tradeReadiness, setTradeReadiness] = useState('');
  const [shariahOnly, setShariahOnly] = useState(false);
  const [minMos, setMinMos] = useState<string>('');
  const [sortBy, setSortBy] = useState<SortKey>('composite_score');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [expandedTicker, setExpandedTicker] = useState<string | null>(null);

  const { data, isLoading, isError } = useQuery({
    queryKey: ['screener', sector, classification, tradeReadiness, shariahOnly, minMos, sortBy, sortDir],
    queryFn: () =>
      endpoints.screener({
        sector: sector || undefined,
        classification: classification || undefined,
        trade_readiness: tradeReadiness || undefined,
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
          <option value="">All Valuation Stances</option>
          <option value="Potentially Undervalued">Potentially Undervalued</option>
          <option value="Approximately Fairly Valued">Approximately Fairly Valued</option>
          <option value="Potentially Overvalued">Potentially Overvalued</option>
          <option value="High Uncertainty">High Uncertainty</option>
          <option value="Insufficient Verified Data">Insufficient Verified Data</option>
        </select>

        <select
          value={tradeReadiness}
          onChange={(e) => setTradeReadiness(e.target.value)}
          className="bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-white"
        >
          <option value="">All Readiness States</option>
          <option value="TRADE_READY">TRADE_READY Only</option>
          <option value="RESEARCH_ONLY">RESEARCH_ONLY</option>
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
      ) : isError ? (
        <div className="p-8 text-rose-400 font-mono text-sm">Failed to run screener query.</div>
      ) : (
        <div className="bg-[#111827] border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-4 py-2 bg-slate-900/60 border-b border-slate-800 text-[11px] text-slate-400 flex flex-wrap justify-between gap-2">
            <span>Click any row to expand its exact 8-pillar ranking attribution, failed readiness gates, and risk flags.</span>
            <span className="font-mono">{sortedRows.length} constituents matched</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-slate-900/90 text-slate-400 border-b border-slate-800 text-left">
                  <th className="px-3 py-3">#</th>
                  <th className="px-3 py-3">Ticker</th>
                  <th className="px-3 py-3">Sector</th>
                  <th className="px-3 py-3">Readiness</th>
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
                  <th className="px-3 py-3">Valuation Stance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60 font-mono">
                {sortedRows.map((r) => {
                  const isBlocked = r.valuation_status === 'INSUFFICIENT_VERIFIED_DATA' || r.fair_value === null;
                  const upsidePos = (r.upside_pct ?? 0) >= 0;
                  const isExpanded = expandedTicker === r.ticker;
                  const pillars: [string, number | null | undefined][] = [
                    ['Cash Flow (20%)', r.cash_flow_score],
                    ['Growth (20%)', r.growth_score],
                    ['Value (16%)', r.value_score],
                    ['Quality (14%)', r.quality_score],
                    ['Momentum (10%)', r.momentum_score],
                    ['Balance Sheet (7%)', r.balance_sheet_score],
                    ['Dividend (7%)', r.dividend_score],
                    ['Low Vol (6%)', r.low_volatility_score],
                  ];
                  return (
                    <Fragment key={r.ticker}>
                      <tr
                        onClick={() => setExpandedTicker(isExpanded ? null : r.ticker)}
                        className={`cursor-pointer hover:bg-slate-800/40 ${isBlocked ? 'opacity-75' : ''} ${isExpanded ? 'bg-slate-800/50' : ''}`}
                      >
                        <td className="px-3 py-2.5 text-slate-400">{r.kmi30_rank ?? '-'}</td>
                        <td className="px-3 py-2.5 font-bold">
                          <Link
                            to={`/valuation/${r.ticker}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectTicker(r.ticker);
                            }}
                            className="text-emerald-300 hover:underline"
                          >
                            {r.ticker}
                          </Link>
                          <div className="text-[9px] text-slate-500 font-normal">
                            {r.base_period || `FY${r.fiscal_year_used ?? '?'}`}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 font-sans text-slate-400">{r.sector_name}</td>
                        <td className="px-3 py-2.5 font-sans">
                          <TradeReadinessBadge
                            status={r.trade_readiness_status}
                            reasons={r.trade_readiness_reasons}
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
                      {isExpanded && (
                        <tr className="bg-slate-900/90">
                          <td colSpan={11} className="px-4 py-3 font-sans">
                            <div className="space-y-2.5">
                              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                                <span className="text-emerald-300 font-semibold">
                                  {r.ticker} &mdash; Why Rank #{r.kmi30_rank ?? '?'} (Composite {fmtNum(r.composite_score, 1)} / 100 | Pillar Coverage {fmtPct(r.data_completeness_score, 0)})
                                </span>
                                <span className="font-mono text-slate-400">
                                  Basis: {r.basis || 'VERIFIED'} | Confidence: {r.valuation_confidence || 'N/A'} | Data Gate: {r.valuation_status}
                                </span>
                              </div>
                              <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 font-mono text-[10px]">
                                {pillars.map(([label, score]) => (
                                  <div key={label} className="bg-[#0d1320] border border-slate-800 rounded p-2">
                                    <div className="text-slate-400 truncate">{label}</div>
                                    <div className="text-white font-bold text-xs mt-0.5">
                                      {score !== null && score !== undefined ? fmtNum(score, 1) : 'N/A'}
                                    </div>
                                  </div>
                                ))}
                              </div>
                              {r.trade_readiness_reasons && r.trade_readiness_reasons.length > 0 && (
                                <div className="text-[11px] text-amber-300/90">
                                  <strong>Readiness Gate Notes:</strong> {r.trade_readiness_reasons.join(' • ')}
                                </div>
                              )}
                              {r.risk_flags && r.risk_flags.length > 0 && (
                                <div className="flex flex-wrap gap-1.5">
                                  {r.risk_flags.map((fl) => (
                                    <span key={fl} className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 font-mono text-[10px]">
                                      {fl}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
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
