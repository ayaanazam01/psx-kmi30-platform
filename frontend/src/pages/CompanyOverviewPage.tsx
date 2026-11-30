import { useParams, Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { AlertTriangle, CheckCircle2, ExternalLink } from 'lucide-react';
import { classificationBadge, endpoints, fmtNum, fmtPKR, fmtPKRCompact, fmtPct, fmtUpsidePct } from '../api/client';
import { QualityStatusBadge } from '../components/ValuationComponents';

export default function CompanyOverviewPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();

  const { data: comp, isLoading } = useQuery({
    queryKey: ['company', ticker],
    queryFn: () => endpoints.company(ticker),
  });

  const { data: mkt } = useQuery({
    queryKey: ['market', ticker],
    queryFn: () => endpoints.marketCompany(ticker, 504),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading {ticker} Research Dossier...</div>;
  if (!comp) return <div className="p-8 text-rose-400">Company not found.</div>;

  const sc = comp.scenarios || {};
  const analytics = mkt?.analytics || {};
  const prices = mkt?.prices || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <h1 className="text-2xl font-bold text-white">{comp.name} ({comp.ticker})</h1>
            <QualityStatusBadge
              status={comp.valuation_status}
              fiscalYearUsed={comp.fiscal_year_used}
              warning={comp.valuation_data_warning}
            />
            <span className={`px-2.5 py-0.5 text-xs rounded border ${classificationBadge(comp.valuation_classification)}`}>
              {comp.valuation_classification}
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Sector: {comp.sector_name} &bull; FY Covered: {(comp.years_covered || []).join(', ') || 'None'}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Link to={`/financials/${ticker}`} className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-white">
            Financial Statements
          </Link>
          <Link to={`/valuation/${ticker}`} className="px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-300 border border-emerald-500/30 text-xs">
            Interactive Valuation
          </Link>
          <a
            href={comp.psx_profile_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-300 hover:text-white"
          >
            PSX Portal <ExternalLink className="w-3 h-3" />
          </a>
        </div>
      </div>

      {/* Valuation & Market Snapshot Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4">
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Market Price</div>
          <div className="text-xl font-bold font-mono text-white mt-1">PKR {fmtNum(comp.latest_price_pkr)}</div>
          <div className="text-[11px] text-slate-500 mt-1">{comp.latest_price_date || 'N/A'}</div>
        </div>
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Base Fair Value</div>
          <div className={`text-xl font-bold font-mono mt-1 ${sc.base_pkr !== null && sc.base_pkr !== undefined ? 'text-emerald-400' : 'text-rose-300'}`}>
            {fmtPKR(sc.base_pkr)}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">
            {sc.base_pkr !== null && sc.base_pkr !== undefined
              ? `Bear ${fmtNum(sc.bear_pkr)} / Bull ${fmtNum(sc.bull_pkr)}`
              : 'Withheld (Unverified Filings)'}
          </div>
        </div>
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Margin of Safety</div>
          <div className="text-xl font-bold font-mono text-white mt-1">
            {sc.margin_of_safety !== null && sc.margin_of_safety !== undefined ? fmtPct(sc.margin_of_safety) : '—'}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">
            Upside: {fmtUpsidePct(sc.implied_upside)}
          </div>
        </div>
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Market Cap &amp; P/E</div>
          <div className="text-lg font-bold font-mono text-white mt-1">{fmtPKRCompact(comp.market_cap_pkr)}</div>
          <div className="text-[11px] text-slate-500 mt-1">PSX P/E TTM: {fmtNum(comp.psx_pe_ttm)}x</div>
        </div>
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Blume Beta &amp; Rank</div>
          <div className="text-xl font-bold font-mono text-white mt-1">
            {fmtNum(analytics.blume_adjusted_beta)}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">
            KMI Rank #{comp.quant_rank?.kmi30_rank ?? '-'} ({fmtNum(comp.quant_rank?.composite_score, 1)})
          </div>
        </div>
      </div>

      {/* Price Chart + Corporate Actions */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-[#111827] border border-slate-800 rounded-xl p-5">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-white">Historical Market Price (PKR)</h2>
            <div className="text-xs font-mono text-slate-400">
              52W: {fmtNum(analytics.low_52w)} &ndash; {fmtNum(analytics.high_52w)} | 12M Return: {fmtPct(analytics.return_12m)}
            </div>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={prices}>
                <XAxis dataKey="date" tick={{ fill: '#64748b', fontSize: 10 }} minTickGap={45} />
                <YAxis domain={['auto', 'auto']} tick={{ fill: '#94a3b8', fontSize: 11 }} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 12 }} />
                <Area type="monotone" dataKey="close" name="Close PKR" stroke="#10b981" fill="#10b981" fillOpacity={0.18} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 flex flex-col">
          <h2 className="text-sm font-semibold text-white mb-3">Recent Corporate Actions</h2>
          <div className="flex-1 overflow-y-auto max-h-60 divide-y divide-slate-800/60 text-xs font-mono">
            {(mkt?.corporate_actions || []).slice(0, 12).map((a: any, i: number) => (
              <div key={i} className="py-2 flex items-center justify-between">
                <div>
                  <div className="text-slate-200">{a.action_type}</div>
                  <div className="text-[11px] text-slate-500">{a.ex_date}</div>
                </div>
                <div className="text-emerald-300">
                  {a.dividend_rate_pkr ? `PKR ${fmtNum(a.dividend_rate_pkr)}` : a.split_ratio ? `${a.split_ratio}:1` : '-'}
                </div>
              </div>
            ))}
            {(mkt?.corporate_actions || []).length === 0 && (
              <div className="py-6 text-center font-sans text-slate-400">No corporate actions logged.</div>
            )}
          </div>
        </div>
      </div>

      {/* Executive Thesis, Strengths, Risks & Limitations */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-4">
        <h2 className="text-sm font-semibold text-white">Institutional Investment Thesis Summary</h2>
        <p className="text-sm text-slate-300 leading-relaxed">{comp.thesis_summary}</p>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
          <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-4">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-400 mb-2">
              <CheckCircle2 className="w-4 h-4" /> Key Strengths
            </div>
            <ul className="text-xs text-slate-300 space-y-1.5 list-disc pl-4">
              {(comp.key_strengths || []).map((s: string, i: number) => <li key={i}>{s}</li>)}
            </ul>
          </div>
          <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-4">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-400 mb-2">
              <AlertTriangle className="w-4 h-4" /> Key Risks &amp; Invalidation
            </div>
            <ul className="text-xs text-slate-300 space-y-1.5 list-disc pl-4">
              {(comp.key_risks_and_invalidation || []).map((s: string, i: number) => <li key={i}>{s}</li>)}
            </ul>
          </div>
          <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-4">
            <div className="text-xs font-semibold text-sky-400 mb-2">Data Coverage &amp; Caveats</div>
            <ul className="text-xs text-slate-300 space-y-1.5 list-disc pl-4">
              {(comp.data_limitations || []).length ? (
                comp.data_limitations.map((s: string, i: number) => <li key={i}>{s}</li>)
              ) : (
                <li>No extraction or coverage caveats flagged.</li>
              )}
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}
