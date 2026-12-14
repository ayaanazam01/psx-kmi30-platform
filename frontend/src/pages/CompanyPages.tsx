/* Company Overview, Financial Statements, Ratio Analysis & Forensic Quality Pages */

import { ProvenanceDrawer, QualityStatusBadge, TradeReadinessBadge } from '../components/ui';
import { useParams, Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { AlertTriangle, CheckCircle2, ExternalLink, FileSearch, ShieldCheck, ShieldAlert, XCircle } from 'lucide-react';
import { classificationBadge, endpoints, fmtNum, fmtPKR, fmtPKRCompact, fmtPct, fmtUpsidePct, formatFundamentalValue, ProvenanceCell } from '../api/client';
import { useState } from 'react';

// --- CompanyOverviewPage.tsx ---

export function CompanyOverviewPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();
  const [priceSeriesMode, setPriceSeriesMode] = useState<'adjusted_close' | 'close'>('adjusted_close');

  const { data: comp, isLoading, isError } = useQuery({
    queryKey: ['company', ticker],
    queryFn: () => endpoints.company(ticker),
  });

  const { data: mkt } = useQuery({
    queryKey: ['market', ticker],
    queryFn: () => endpoints.marketCompany(ticker, 504),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading {ticker} Research Dossier...</div>;
  if (isError || !comp) return <div className="p-8 text-rose-400">Company not found or failed to load.</div>;

  const sc = comp.scenarios || {};
  const analytics = mkt?.analytics || {};
  const prices = mkt?.prices || [];
  const pillars = comp.quant_rank?.pillars || null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-2xl font-bold text-white">{comp.name} ({comp.ticker})</h1>
            <QualityStatusBadge
              status={comp.valuation_status}
              fiscalYearUsed={comp.fiscal_year_used}
              warning={comp.valuation_data_warning}
            />
            {comp.trade_readiness && (
              <TradeReadinessBadge
                status={comp.trade_readiness.status}
                reasons={comp.trade_readiness.reasons}
              />
            )}
            <span className={`px-2.5 py-0.5 text-xs rounded border ${classificationBadge(comp.valuation_classification)}`}>
              Stance: {comp.valuation_classification}
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1 font-mono">
            Sector: {comp.sector_name} &bull; Base: {comp.base_period || `FY${comp.fiscal_year_used ?? '?'}`} ({comp.basis || 'VERIFIED'}) &bull; Confidence: {comp.valuation_confidence || 'N/A'} &bull; FY Covered: {(comp.years_covered || []).join(', ') || 'None'}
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
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-white">Historical Market Price (PKR)</h2>
              <div className="flex items-center gap-1 bg-slate-900 border border-slate-800 rounded p-0.5 text-[10px] font-mono">
                <button
                  type="button"
                  onClick={() => setPriceSeriesMode('adjusted_close')}
                  className={`px-2 py-0.5 rounded ${priceSeriesMode === 'adjusted_close' ? 'bg-emerald-500/20 text-emerald-300' : 'text-slate-400'}`}
                >
                  Split/Div Adj
                </button>
                <button
                  type="button"
                  onClick={() => setPriceSeriesMode('close')}
                  className={`px-2 py-0.5 rounded ${priceSeriesMode === 'close' ? 'bg-emerald-500/20 text-emerald-300' : 'text-slate-400'}`}
                >
                  Raw Close
                </button>
              </div>
            </div>
            <div className="text-xs font-mono text-slate-400">
              52W (Adj): {fmtNum(analytics.low_52w)} &ndash; {fmtNum(analytics.high_52w)} | 12M Return: {fmtPct(analytics.return_12m)}
            </div>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={prices}>
                <XAxis dataKey="date" tick={{ fill: '#64748b', fontSize: 10 }} minTickGap={45} />
                <YAxis domain={['auto', 'auto']} tick={{ fill: '#94a3b8', fontSize: 11 }} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 12 }} />
                <Area
                  type="monotone"
                  dataKey={priceSeriesMode}
                  name={priceSeriesMode === 'adjusted_close' ? 'Adjusted Close PKR' : 'Raw Close PKR'}
                  stroke="#10b981"
                  fill="#10b981"
                  fillOpacity={0.18}
                />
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

      {/* 8-Pillar Quantitative Ranking Attribution */}
      {pillars && (
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-white">
                Why Rank #{comp.quant_rank?.kmi30_rank ?? '-'} &mdash; 8-Pillar Cross-Sectional Factor Attribution
              </h2>
              <p className="text-[11px] text-slate-400 mt-0.5">
                Composite {fmtNum(comp.quant_rank?.composite_score, 1)} / 100 | Sector Rank #{comp.quant_rank?.sector_rank ?? '-'} | Pillar Coverage {fmtPct(comp.quant_rank?.data_completeness_score, 0)} (missing pillars re-weighted automatically)
              </p>
            </div>
            {comp.trade_readiness?.reasons?.length > 0 && (
              <span className="text-[11px] font-mono text-amber-300">
                Readiness Notes: {comp.trade_readiness.reasons[0]}
              </span>
            )}
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 font-mono text-xs">
            {[
              ['Cash Flow', '20%', pillars.cash_flow_score],
              ['Growth', '20%', pillars.growth_score],
              ['Value', '16%', pillars.value_score],
              ['Quality', '14%', pillars.quality_score],
              ['Momentum', '10%', pillars.momentum_score],
              ['Balance Sht', '7%', pillars.balance_sheet_score],
              ['Dividend', '7%', pillars.dividend_score],
              ['Low Vol', '6%', pillars.low_volatility_score],
            ].map(([lbl, wt, val]) => (
              <div key={String(lbl)} className="bg-slate-900/80 border border-slate-800 rounded-lg p-2.5">
                <div className="text-[10px] text-slate-400 flex justify-between">
                  <span>{String(lbl)}</span>
                  <span className="text-slate-500">{String(wt)}</span>
                </div>
                <div className="text-sm font-bold text-white mt-1">
                  {val !== null && val !== undefined ? fmtNum(Number(val), 1) : 'N/A'}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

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

// --- FinancialStatementsPage.tsx ---

export function FinancialStatementsPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();
  const [basis, setBasis] = useState<string | undefined>(undefined);
  const [tab, setTab] = useState<'PL' | 'BS' | 'CF'>('PL');
  const [drawerState, setDrawerState] = useState<{
    open: boolean;
    fy?: string;
    concept?: string;
    cell?: ProvenanceCell | null;
  }>({ open: false });

  const { data, isLoading, isError } = useQuery({
    queryKey: ['financials', ticker, basis],
    queryFn: () => endpoints.financials(ticker, basis),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading {ticker} Statements...</div>;
  if (isError || !data) return <div className="p-8 text-rose-400 font-mono text-sm">Failed to load {ticker} financial statements.</div>;

  const years: number[] = data?.years || [];
  const rows: any[] = data?.statements?.[tab] || [];
  const bases: string[] = data?.available_bases || [];
  const tabMeta: any[] = (data?.metadata || []).filter((m: any) => m.statement_type === tab);

  const formatCellVal = (concept: string, val: number) => {
    if (concept === 'eps_basic' || concept === 'eps_diluted') return `${fmtNum(val, 2)} PKR`;
    return fmtPKRCompact(val);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white">
            Normalized Financial Statements &mdash; {data?.company_name} ({ticker})
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Click any financial value to inspect its SHA-256 PDF source, page number, note ref, and bounding box
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {bases.map((b) => (
            <button
              key={b}
              onClick={() => setBasis(b)}
              className={`px-3 py-1.5 rounded-lg text-xs font-mono border ${
                data?.selected_basis === b
                  ? 'bg-emerald-500/20 border-emerald-500/40 text-emerald-300'
                  : 'bg-slate-900 border-slate-700 text-slate-400'
              }`}
            >
              {b}
            </button>
          ))}
        </div>
      </div>

      {/* Statement Tabs */}
      <div className="flex gap-2 border-b border-slate-800 pb-2">
        {[
          { k: 'PL', label: 'Income Statement (PL)' },
          { k: 'BS', label: 'Balance Sheet (BS)' },
          { k: 'CF', label: 'Cash Flow Statement (CF)' },
        ].map((t) => (
          <button
            key={t.k}
            onClick={() => setTab(t.k as 'PL' | 'BS' | 'CF')}
            className={`px-4 py-2 rounded-lg text-xs font-medium ${
              tab === t.k ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Statement Verification & Scale Audit Strip */}
      {tabMeta.length > 0 && (
        <div className="flex flex-wrap gap-2 text-[10px] font-mono">
          {tabMeta.map((m: any) => (
            <div
              key={`${m.fiscal_year}-${m.source_file_name}`}
              title={`Source: ${m.source_file_name} | Period End: ${m.period_end_date} | Filing: ${m.filing_date} | Scale: x${m.reporting_scale} | Method: ${m.extraction_method}`}
              className={`px-2 py-1 rounded border ${
                m.validation_status === 'VERIFIED'
                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25'
                  : m.validation_status === 'REVIEW_REQUIRED'
                    ? 'bg-amber-500/10 text-amber-300 border-amber-500/25'
                    : 'bg-rose-500/10 text-rose-300 border-rose-500/25'
              }`}
            >
              FY{m.fiscal_year}: {m.validation_status} (&times;{fmtNum(m.reporting_scale, 0)})
            </div>
          ))}
        </div>
      )}

      {/* Multi-Year Table */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-slate-900/90 text-slate-400 border-b border-slate-800 text-left">
                <th className="px-4 py-3">Canonical Line Item</th>
                <th className="px-4 py-3">Verbatim Source Label</th>
                {years.map((y) => (
                  <th key={y} className="px-4 py-3 text-right font-mono">
                    FY{y}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={2 + years.length} className="px-4 py-8 text-center text-slate-400">
                    No {tab} statement lines available for {ticker} ({data?.selected_basis || 'N/A'}).
                  </td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr key={r.concept_code} className="hover:bg-slate-800/40">
                    <td className="px-4 py-2.5 font-mono text-emerald-300">{r.concept_code}</td>
                    <td className="px-4 py-2.5 text-slate-300">{r.raw_label}</td>
                    {years.map((y) => {
                      const cell: ProvenanceCell | undefined = r.values?.[String(y)];
                      return (
                        <td key={y} className="px-4 py-2.5 text-right font-mono">
                          {cell ? (
                            <button
                              onClick={() =>
                                setDrawerState({
                                  open: true,
                                  fy: String(y),
                                  concept: r.concept_code,
                                  cell,
                                })
                              }
                              title="Inspect PDF Provenance"
                              className="inline-flex items-center gap-1 text-white hover:text-emerald-300 underline decoration-dotted decoration-slate-600"
                            >
                              {formatCellVal(r.concept_code, cell.normalized_value_pkr)}
                              <FileSearch className="w-3 h-3 text-slate-500" />
                            </button>
                          ) : (
                            <span className="text-slate-600">N/A</span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Provenance Slide-over */}
      <ProvenanceDrawer
        open={drawerState.open}
        onClose={() => setDrawerState({ open: false })}
        ticker={ticker}
        fiscalYear={drawerState.fy}
        conceptCode={drawerState.concept}
        cell={drawerState.cell}
      />
    </div>
  );
}

// --- RatioAnalysisPage.tsx ---

const CATEGORIES = ['PROFITABILITY', 'LIQUIDITY', 'LEVERAGE', 'EFFICIENCY', 'GROWTH', 'CASH_FLOW', 'DIVIDEND'];

export function RatioAnalysisPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();
  const [cat, setCat] = useState('PROFITABILITY');
  const [basis, setBasis] = useState<string | undefined>(undefined);
  const [divReceived, setDivReceived] = useState<number>(10000);
  const [ratioInspector, setRatioInspector] = useState<{
    metricName: string;
    formula: string;
    fy: string;
    valueText: string;
    cell: any;
  } | null>(null);

  const { data, isLoading, isError } = useQuery({
    queryKey: ['ratios', ticker, basis],
    queryFn: () => endpoints.ratios(ticker, basis),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading {ticker} Ratios &amp; Shariah Scorecard...</div>;
  if (isError || !data) return <div className="p-8 text-rose-400 font-mono text-sm">Failed to load {ticker} ratio analysis.</div>;

  const years: number[] = data?.years || [];
  const rows: any[] = data?.categories?.[cat] || [];
  const availableBases: string[] = data?.available_bases || [];
  const latestShariah = data?.shariah_history?.[0];
  const shariahMeth = data?.shariah_methodology;
  const purFactor = latestShariah?.purification_factor ?? 0;
  const purAmount = divReceived * purFactor;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white">Fundamental Ratios &amp; Shariah Screening &mdash; {ticker}</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Multi-year ratio decomposition ({data?.selected_basis || 'N/A'}) | Price As-Of: {data?.as_of_price_date || 'N/A'} | Click any figure to audit formula, inputs &amp; PDF source page
          </p>
        </div>
        {availableBases.length > 1 && (
          <div className="flex items-center gap-1.5 bg-[#111827] border border-slate-800 rounded-lg p-1 text-xs font-mono">
            {availableBases.map((b) => (
              <button
                key={b}
                type="button"
                onClick={() => setBasis(b)}
                className={`px-2.5 py-1 rounded ${
                  data?.selected_basis === b
                    ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                {b}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Category Pills */}
      <div className="flex flex-wrap gap-2">
        {CATEGORIES.map((c) => (
          <button
            key={c}
            onClick={() => setCat(c)}
            className={`px-3 py-1.5 rounded-lg text-xs font-mono border ${
              cat === c
                ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                : 'bg-[#111827] text-slate-400 border-slate-800 hover:text-white'
            }`}
          >
            {c}
          </button>
        ))}
      </div>

      {/* Ratio Table */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-slate-900/90 text-slate-400 border-b border-slate-800 text-left">
                <th className="px-4 py-3">Metric</th>
                <th className="px-4 py-3">Formula</th>
                {years.map((y) => (
                  <th key={y} className="px-4 py-3 text-right font-mono">
                    FY{y}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={2 + years.length} className="px-4 py-6 text-center text-slate-400">
                    No metrics available in {cat}.
                  </td>
                </tr>
              ) : (
                rows.map((m) => (
                  <tr key={m.metric_code} className="hover:bg-slate-800/40">
                    <td className="px-4 py-2.5 text-white font-medium">{m.metric_name}</td>
                    <td className="px-4 py-2.5 text-slate-400 font-mono text-[11px]">{m.formula}</td>
                    {years.map((y) => {
                      const cell = m.values?.[String(y)];
                      const valTxt = formatFundamentalValue(m.metric_code, m.unit, cell?.value);
                      return (
                        <td
                          key={y}
                          title={cell?.status_reason || 'Click to inspect formula, inputs, period end, publication date & PDF source'}
                          className="px-4 py-2.5 text-right font-mono"
                        >
                          {cell ? (
                            <button
                              type="button"
                              onClick={() =>
                                setRatioInspector({
                                  metricName: m.metric_name,
                                  formula: m.formula,
                                  fy: `FY${y}`,
                                  valueText: cell.is_applicable ? valTxt : 'N/A (Not Applicable)',
                                  cell,
                                })
                              }
                              className={`underline decoration-dotted decoration-slate-600 hover:text-emerald-300 ${
                                cell.is_applicable && cell.value !== null ? 'text-white' : 'text-slate-500'
                              }`}
                            >
                              {cell.is_applicable ? valTxt : 'N/A'}
                            </button>
                          ) : (
                            <span className="text-slate-600 text-[10px]">N/A</span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Click-any-cell Ratio Provenance Inspector */}
      {ratioInspector && (
        <div className="bg-[#0f172a] border border-emerald-500/40 rounded-xl p-4 space-y-2 text-xs">
          <div className="flex items-center justify-between border-b border-slate-800 pb-2">
            <div className="font-mono font-semibold text-emerald-300">
              Audit Provenance: {ratioInspector.metricName} ({ratioInspector.fy} &mdash; {data?.selected_basis}) = {ratioInspector.valueText}
            </div>
            <button
              type="button"
              onClick={() => setRatioInspector(null)}
              className="text-slate-400 hover:text-white font-mono text-[11px] px-2 py-0.5 rounded bg-slate-800"
            >
              Close
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 font-mono text-[11px]">
            <div className="space-y-1">
              <div className="text-slate-400">Formula: <span className="text-slate-200">{ratioInspector.formula}</span></div>
              <div className="text-slate-400">
                Period End: <span className="text-slate-200">{ratioInspector.cell?.provenance?.period_end_date || 'N/A'}</span> |
                Published: <span className="text-slate-200">{ratioInspector.cell?.provenance?.publication_date || 'N/A'}</span>
              </div>
              {ratioInspector.cell?.status_reason && (
                <div className="text-amber-300">Note / Reason: {ratioInspector.cell.status_reason}</div>
              )}
              <div className="text-slate-400">
                Source PDFs: <span className="text-slate-300">{(ratioInspector.cell?.provenance?.sources || []).join(', ') || 'N/A'}</span>
              </div>
              {ratioInspector.cell?.provenance?.statement_statuses && (
                <div className="text-slate-400">
                  Statement Gates: <span className="text-emerald-300">{JSON.stringify(ratioInspector.cell.provenance.statement_statuses)}</span>
                </div>
              )}
            </div>
            <div className="bg-slate-900/90 border border-slate-800 rounded-lg p-2.5">
              <div className="text-slate-400 mb-1">Exact Calculation Inputs (PKR normalized):</div>
              <pre className="text-[10px] text-slate-200 overflow-x-auto">{JSON.stringify(ratioInspector.cell?.inputs || {}, null, 2)}</pre>
            </div>
          </div>
        </div>
      )}

      {/* KMI-30 Shariah Scorecard + Purification Calculator */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-[#111827] border border-slate-800 rounded-xl p-5">
          <div className="flex items-center justify-between mb-2">
            <div>
              <h2 className="text-sm font-semibold text-white">KMI-30 Six-Point Shariah Scorecard (FY{latestShariah?.fiscal_year || 'N/A'})</h2>
              {shariahMeth && (
                <p className="text-[10px] font-mono text-slate-400 mt-0.5">
                  Methodology: {shariahMeth.name} v{shariahMeth.version} | Effective: {shariahMeth.effective_date} | Authority: {shariahMeth.authority}
                </p>
              )}
            </div>
            {latestShariah ? (
              <span
                title={latestShariah.provenance_note || ''}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-mono border ${
                  latestShariah.compliance_classification === 'VERIFIED_ISLAMIC_BANK' ||
                  latestShariah.compliance_classification === 'VERIFIED_NOTE_PASS' ||
                  latestShariah.compliance_classification === 'PASS_CONSERVATIVE_PROXY' ||
                  latestShariah.is_compliant
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                    : latestShariah.compliance_classification === 'PROXY_FLAGGED_FOOTNOTE_REQUIRED'
                      ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                      : 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                }`}
              >
                {latestShariah.is_compliant ? <ShieldCheck className="w-3.5 h-3.5" /> : <ShieldAlert className="w-3.5 h-3.5" />}
                {latestShariah.compliance_classification === 'VERIFIED_ISLAMIC_BANK'
                  ? 'VERIFIED ISLAMIC BANK'
                  : latestShariah.compliance_classification === 'VERIFIED_NOTE_PASS'
                    ? 'VERIFIED PASS (AUDITED NOTE)'
                    : latestShariah.compliance_classification === 'PASS_CONSERVATIVE_PROXY'
                      ? 'PASS (CONSERVATIVE PROXY)'
                      : latestShariah.compliance_classification === 'PROXY_FLAGGED_FOOTNOTE_REQUIRED'
                        ? 'PROXY FLAGGED (FOOTNOTE NEEDED)'
                        : latestShariah.compliance_classification === 'FAIL_VERIFIED_SCREEN'
                          ? 'FAIL (VERIFIED SCREEN)'
                          : latestShariah.is_compliant
                            ? 'SHARIAH COMPLIANT'
                            : 'SCREEN FLAGGED'}
              </span>
            ) : (
              <span className="text-xs text-slate-500">Unscreened</span>
            )}
          </div>

          {latestShariah?.provenance_note && (
            <div className="mb-3 text-[11px] text-slate-300 bg-slate-900/80 border border-slate-800 rounded-lg px-3 py-2 leading-relaxed">
              {latestShariah.provenance_note}
            </div>
          )}

          {latestShariah ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              {[
                { key: 'core_business', name: '1. Core Business Halal', ratio: latestShariah.core_business_compliant ? 'Halal' : 'Prohibited', limit: 'Allowed Activity', pass: latestShariah.core_business_compliant },
                { key: 'debt_to_assets', name: '2. Interest-Bearing Debt / Assets', ratio: fmtPct(latestShariah.debt_to_assets, 2), limit: '< 37.0%', pass: latestShariah.debt_screen_passed },
                { key: 'non_compliant_investments', name: '3. Non-Compliant Inv. / Assets', ratio: fmtPct(latestShariah.non_compliant_investments_ratio, 2), limit: '< 33.0%', pass: latestShariah.investments_screen_passed },
                { key: 'non_compliant_income', name: '4. Non-Compliant Income / Rev', ratio: fmtPct(latestShariah.non_compliant_income_ratio, 2), limit: '< 5.0%', pass: latestShariah.income_screen_passed },
                { key: 'illiquid_assets', name: '5. Illiquid Assets / Total Assets', ratio: fmtPct(latestShariah.illiquid_to_assets_ratio, 2), limit: '>= 25.0%', pass: latestShariah.illiquid_screen_passed },
                { key: 'price_vs_nlaps', name: '6. Market Price >= NLAPS', ratio: `${fmtNum(latestShariah.market_price)} vs ${fmtNum(latestShariah.net_liquid_assets_per_share)}`, limit: 'Price >= NLAPS', pass: latestShariah.price_to_nlaps_passed },
              ].map((s) => {
                const basisTag = latestShariah.screen_data_basis?.[s.key];
                const isProxy = basisTag === 'PROXY_UPPER_BOUND';
                return (
                  <div key={s.name} className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 flex items-center justify-between gap-2">
                    <div>
                      <div className="text-slate-200 font-medium flex items-center gap-1.5 flex-wrap">
                        <span>{s.name}</span>
                        {basisTag && (
                          <span className={`px-1.5 py-0.5 rounded text-[9px] font-mono ${isProxy ? 'bg-amber-500/15 text-amber-300' : 'bg-slate-800 text-slate-400'}`}>
                            {isProxy ? 'PROXY' : basisTag === 'ISLAMIC_BANK_EXEMPT' ? 'EXEMPT' : 'VERIFIED'}
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-500 font-mono mt-0.5">
                        Observed: {s.ratio} | Threshold: {s.limit}
                      </div>
                    </div>
                    <span className={`px-2 py-0.5 rounded text-[10px] font-mono shrink-0 ${s.pass ? 'bg-emerald-500/20 text-emerald-300' : isProxy ? 'bg-amber-500/20 text-amber-300' : 'bg-rose-500/20 text-rose-300'}`}>
                      {s.pass ? 'PASS' : isProxy ? 'PROXY FLAG' : 'FAIL'}
                    </span>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-xs text-slate-400">Insufficient financial statement items to compute KMI-30 screens.</div>
          )}
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-4">
          <h2 className="text-sm font-semibold text-white">Dividend Purification Calculator</h2>
          <p className="text-xs text-slate-400">
            Charitable purification obligation = Cash Dividends &times; Non-Compliant Income Ratio ({fmtPct(purFactor, 2)}).
          </p>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Gross Dividends Received (PKR)</label>
            <input
              type="number"
              min={0}
              value={divReceived}
              onChange={(e) => setDivReceived(Math.max(0, Number(e.target.value)))}
              className="w-full bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm font-mono text-white"
            />
          </div>
          <div className="bg-slate-900/90 border border-slate-800 rounded-lg p-4">
            <div className="text-xs text-slate-400">Required Charity Purification</div>
            <div className="text-xl font-bold font-mono text-emerald-400 mt-1">
              PKR {fmtNum(purAmount, 2)}
            </div>
            <div className="text-[11px] text-slate-500 font-mono mt-1">
              Net Halal Retained: PKR {fmtNum(divReceived - purAmount, 2)}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// --- ForensicQualityPage.tsx ---

export function ForensicQualityPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();

  const { data, isLoading } = useQuery({
    queryKey: ['ratios', ticker],
    queryFn: () => endpoints.ratios(ticker),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading Forensic Quality...</div>;

  const forensicList: any[] = data?.categories?.FORENSIC || [];
  const years: number[] = data?.years || [];
  const latestYr = years.length ? String(years[years.length - 1]) : undefined;

  const byCode: Record<string, any> = {};
  forensicList.forEach((f) => {
    byCode[f.metric_code] = f;
  });

  const mCell = latestYr ? byCode.beneish_m_score?.values?.[latestYr] : null;
  const zCell = latestYr ? byCode.altman_z_prime?.values?.[latestYr] : null;
  const sCell = latestYr ? byCode.sloan_accrual_ratio?.values?.[latestYr] : null;
  const fCell = latestYr ? byCode.piotroski_f_score?.values?.[latestYr] : null;

  const piotroskiSignals: Record<string, boolean> = fCell?.inputs || {};

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white">Forensic Accounting &amp; Earnings Quality &mdash; {ticker}</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Quantitative screening diagnostics (Beneish M-Score, Altman Z&apos;, Sloan Accruals, Piotroski F-Score) &mdash; diagnostic flags, not proof of impropriety
        </p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Piotroski F-Score (FY{latestYr || '-'})</div>
          <div className="text-2xl font-bold font-mono text-white mt-1">
            {fCell?.value !== null && fCell?.value !== undefined ? `${fCell.value} / 9` : 'N/A'}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">{fCell?.status_reason || 'Insufficient history'}</div>
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Beneish M-Score</div>
          <div className="text-2xl font-bold font-mono text-white mt-1">
            {mCell?.is_applicable ? fmtNum(mCell?.value, 3) : 'N/A'}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">{mCell?.status_reason || 'Threshold > -1.78'}</div>
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Altman Z&apos;-Score (EM)</div>
          <div className="text-2xl font-bold font-mono text-white mt-1">
            {zCell?.is_applicable ? fmtNum(zCell?.value, 2) : 'N/A'}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">{zCell?.status_reason || 'Safe > 2.90 | Grey 1.23-2.90'}</div>
        </div>

        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Sloan Accrual Ratio</div>
          <div className="text-2xl font-bold font-mono text-white mt-1">
            {sCell?.value !== null && sCell?.value !== undefined ? `${(sCell.value * 100).toFixed(1)}%` : 'N/A'}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">{sCell?.status_reason || '(PAT - CFO) / Avg Assets'}</div>
        </div>
      </div>

      {/* Piotroski 9 Signals */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 text-emerald-400" /> Piotroski 9-Signal Breakdown (FY{latestYr || '-'})
        </h2>
        {Object.keys(piotroskiSignals).length === 0 ? (
          <div className="text-xs text-slate-400">Prior fiscal year required to compute Piotroski F-Score signals.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            {Object.entries(piotroskiSignals).map(([k, passed]) => (
              <div
                key={k}
                className="bg-slate-900/70 border border-slate-800 rounded-lg px-3.5 py-2.5 flex items-center justify-between"
              >
                <span className="font-mono text-slate-200">{k}</span>
                {passed ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                ) : (
                  <XCircle className="w-4 h-4 text-rose-400" />
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Historical Forensic Table */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-slate-900/90 text-slate-400 border-b border-slate-800 text-left">
                <th className="px-4 py-3">Forensic Diagnostic</th>
                <th className="px-4 py-3">Formula / Threshold</th>
                {years.map((y) => (
                  <th key={y} className="px-4 py-3 text-right font-mono">
                    FY{y}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {forensicList.map((f) => (
                <tr key={f.metric_code} className="hover:bg-slate-800/40">
                  <td className="px-4 py-2.5 text-white font-medium">{f.metric_name}</td>
                  <td className="px-4 py-2.5 text-slate-400 font-mono text-[11px]">{f.formula}</td>
                  {years.map((y) => {
                    const cell = f.values?.[String(y)];
                    return (
                      <td key={y} className="px-4 py-2.5 text-right font-mono">
                        {cell && cell.is_applicable && cell.value !== null ? (
                          <span>{fmtNum(cell.value, 2)}</span>
                        ) : (
                          <span className="text-slate-600">N/A</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
