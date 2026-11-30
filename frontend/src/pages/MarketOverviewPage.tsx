import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import {
  Bar,
  BarChart,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ArrowUpRight, Layers, ShieldCheck, TrendingUp, Activity } from 'lucide-react';
import { classificationBadge, classificationLabel, endpoints, fmtNum, fmtPKRCompact, fmtPct, apiUrl } from '../api/client';

const COLORS = ['#10b981', '#0ea5e9', '#6366f1', '#f59e0b', '#ec4899', '#8b5cf6', '#14b8a6', '#f43f5e'];

export default function MarketOverviewPage({ onSelectTicker }: { onSelectTicker: (t: string) => void }) {
  const { data: dash, isLoading } = useQuery({
    queryKey: ['dashboard'],
    queryFn: endpoints.dashboard,
  });

  if (isLoading) {
    return <div className="p-8 text-slate-400 font-mono text-sm">Loading KMI-30 Market Intelligence...</div>;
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
            <span>Screening Candidates (Valuation Methods Disagree)</span>
            <TrendingUp className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-bold font-mono text-white mt-2">
            {dash?.valuation_distribution?.['Potentially Undervalued'] ?? 0}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">
            Strict &ge;25% Margin of Safety + Quality Gate
          </div>
          <div className="text-[10px] font-mono text-slate-500 mt-0.5">
            {dash?.valuation_metadata?.methodology_version ?? 'v1.0.0'} &middot; COMPOSITE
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
                          <div className="text-[10px] font-mono text-slate-300">{formatMethod('DCF_FCFF', 'DCF')}</div>
                          <div className="text-[10px] font-mono text-slate-300">{formatMethod('RELATIVE_MULTIPLES', 'Rel.Mult')}</div>
                          <div className="text-[10px] font-mono text-slate-300">{formatMethod('DDM_TWO_STAGE', 'DDM')}</div>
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
