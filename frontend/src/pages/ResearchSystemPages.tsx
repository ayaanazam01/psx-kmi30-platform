/* ML Research Lab, Equity Research Reports, Data Quality & Methodology Pages */

import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { AlertCircle, CheckCircle2, FlaskConical, Download, FileText } from 'lucide-react';
import { endpoints, fmtNum, fmtPKR, fmtPct, apiUrl } from '../api/client';
import { TradeReadinessBadge } from '../components/ui';
import { useParams } from 'react-router-dom';

// --- MLResearchPage.tsx ---

export function MLResearchPage() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['mlExperiments'],
    queryFn: endpoints.mlExperiments,
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading ML Experiment Lab...</div>;
  if (isError || !data) return <div className="p-8 text-rose-400 font-mono text-sm">Failed to load ML experiment diagnostics.</div>;

  const experiments = data?.experiments || [];
  const baselines = data?.baselines || {};
  const bestModel = experiments.find((m: any) => m.model_name === 'XGBRegressor') || experiments[0];
  const featData = Object.entries(bestModel?.feature_importance || {}).map(([name, val]) => ({
    feature: name,
    importance: Number(val),
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <FlaskConical className="w-5 h-5 text-emerald-400" /> Point-in-Time Machine Learning Research Lab
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Purged walk-forward cross-validation (publication_date + 2d lag &le; signal_date, 45d embargo, 37.5bps PSX tx cost) vs mandatory simple baselines
          </p>
        </div>
        <span className={`px-2.5 py-1 rounded font-mono text-xs border ${
          data?.ml_promotion_status === 'VALIDATED'
            ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
            : 'bg-rose-500/15 text-rose-300 border-rose-500/30'
        }`}>
          ML Promotion Gate: {data?.ml_promotion_status || 'DISABLED'}
        </span>
      </div>

      {/* Empirical Honesty Banner */}
      <div
        className={`border rounded-xl p-4 flex items-start gap-3 ${
          data?.any_model_beats_baseline
            ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-200'
            : 'bg-amber-500/10 border-amber-500/30 text-amber-200'
        }`}
      >
        {data?.any_model_beats_baseline ? (
          <CheckCircle2 className="w-5 h-5 shrink-0 mt-0.5 text-emerald-400" />
        ) : (
          <AlertCircle className="w-5 h-5 shrink-0 mt-0.5 text-amber-400" />
        )}
        <div className="text-xs space-y-1">
          <div className="font-semibold">
            {data?.any_model_beats_baseline
              ? 'Empirical Signal Detected Above Baselines'
              : 'Null-Result Honesty Policy Active: Complex ML Does Not Outperform Simple Baselines'}
          </div>
          <p className="text-slate-300">
            {bestModel?.limitations_summary ||
              'Evaluated strictly out-of-sample with zero lookahead bias and realistic Pakistan transaction costs.'}
          </p>
        </div>
      </div>

      {/* Baselines Comparison */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {Object.entries(baselines).map(([name, vals]: [string, any]) => (
          <div key={name} className="bg-[#111827] border border-slate-800 rounded-xl p-4">
            <div className="text-xs font-mono text-slate-400">MANDATORY BASELINE</div>
            <div className="text-sm font-semibold text-white mt-1">{name.replace(/_/g, ' ')}</div>
            <div className="text-xl font-bold font-mono text-sky-400 mt-2">
              Net OOS Sharpe: {fmtNum(vals?.oos_sharpe_net, 3)}
            </div>
          </div>
        ))}
      </div>

      {/* Model Comparison Table */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-slate-900/90 text-slate-400 border-b border-slate-800 text-left">
                <th className="px-4 py-3">Model</th>
                <th className="px-4 py-3 text-right">Samples</th>
                <th className="px-4 py-3 text-right">Folds</th>
                <th className="px-4 py-3 text-right">Mean IC</th>
                <th className="px-4 py-3 text-right">HAC t-Stat</th>
                <th className="px-4 py-3 text-right">DSR Prob</th>
                <th className="px-4 py-3 text-right">OOS RMSE</th>
                <th className="px-4 py-3 text-right">Net Sharpe</th>
                <th className="px-4 py-3 text-center">Gate Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono">
              {experiments.map((m: any) => (
                <tr key={m.run_id} className="hover:bg-slate-800/40">
                  <td className="px-4 py-2.5 text-white font-semibold">{m.model_name}</td>
                  <td className="px-4 py-2.5 text-right">{m.n_samples}</td>
                  <td className="px-4 py-2.5 text-right">{m.n_folds}</td>
                  <td className="px-4 py-2.5 text-right">{fmtNum(m.mean_spearman_ic, 4)}</td>
                  <td className="px-4 py-2.5 text-right">{fmtNum(m.hac_t_stat, 2)}</td>
                  <td className="px-4 py-2.5 text-right">{fmtPct(m.deflated_sharpe_prob, 1)}</td>
                  <td className="px-4 py-2.5 text-right">{fmtNum(m.oos_rmse, 4)}</td>
                  <td className="px-4 py-2.5 text-right text-emerald-300">{fmtNum(m.oos_sharpe_net, 3)}</td>
                  <td className="px-4 py-2.5 text-center">
                    <span
                      className={`px-2 py-0.5 rounded text-[10px] ${
                        m.beats_baseline ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/15 text-rose-300'
                      }`}
                    >
                      {m.promotion_status || (m.beats_baseline ? 'VALIDATED' : 'DISABLED')}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Permutation Feature Importance */}
      {featData.length > 0 && (
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
          <h2 className="text-sm font-semibold text-white mb-4">
            Out-of-Sample Permutation Feature Importance ({bestModel?.model_name})
          </h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={featData} layout="vertical">
                <XAxis type="number" tick={{ fill: '#94a3b8', fontSize: 10 }} />
                <YAxis type="category" dataKey="feature" width={140} tick={{ fill: '#e2e8f0', fontSize: 11 }} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', fontSize: 12 }} />
                <Bar dataKey="importance" fill="#38bdf8" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
}

// --- ResearchReportPage.tsx ---

export function ResearchReportPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();

  const { data: comp, isLoading } = useQuery({
    queryKey: ['company', ticker],
    queryFn: () => endpoints.company(ticker),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Preparing {ticker} Research Report...</div>;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <FileText className="w-5 h-5 text-emerald-400" /> Institutional Equity Research Exports &mdash; {ticker}
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Download complete tearsheets, markdown investment memos, and normalized statement CSVs
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            href={apiUrl(`/reports/${ticker}/download?format=html`)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-500 text-slate-950 font-semibold text-xs hover:bg-emerald-400"
          >
            <Download className="w-3.5 h-3.5" /> HTML Tearsheet
          </a>
          <a
            href={apiUrl(`/reports/${ticker}/download?format=md`)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 text-white text-xs hover:bg-slate-700"
          >
            <Download className="w-3.5 h-3.5" /> Markdown Memo
          </a>
          <a
            href={apiUrl(`/reports/${ticker}/download?format=csv`)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 text-white text-xs hover:bg-slate-700"
          >
            <Download className="w-3.5 h-3.5" /> Financials CSV
          </a>
        </div>
      </div>

      {/* Preview Panel */}
      {comp && (
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-6 space-y-5">
          <div className="border-b border-slate-800 pb-4">
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-lg font-bold text-white">{comp.name} ({ticker}) &mdash; Equity Research Preview</h2>
              {comp.trade_readiness && (
                <TradeReadinessBadge status={comp.trade_readiness.status} reasons={comp.trade_readiness.reasons} />
              )}
            </div>
            <div className="text-xs text-slate-400 mt-1">
              Sector: {comp.sector_name} | Valuation Stance: {comp.valuation_classification} | Coverage FYs: {(comp.years_covered || []).join(', ')}
            </div>
            <div className="text-[11px] text-slate-500 mt-1">
              Decision-support research report only &mdash; Trade-Readiness verifies data/model/liquidity integrity and is NOT a buy/sell recommendation.
            </div>
          </div>

          <p className="text-sm text-slate-200 leading-relaxed">{comp.thesis_summary}</p>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 font-mono text-xs">
            <div className="bg-slate-900 rounded-lg p-3">
              <div className="text-slate-400">Bear Value</div>
              <div className="text-white font-bold mt-1">{fmtPKR(comp.scenarios?.bear_pkr)}</div>
            </div>
            <div className="bg-slate-900 rounded-lg p-3">
              <div className="text-slate-400">Base Value</div>
              <div className="text-emerald-400 font-bold mt-1">{fmtPKR(comp.scenarios?.base_pkr)}</div>
            </div>
            <div className="bg-slate-900 rounded-lg p-3">
              <div className="text-slate-400">Bull Value</div>
              <div className="text-white font-bold mt-1">{fmtPKR(comp.scenarios?.bull_pkr)}</div>
            </div>
            <div className="bg-slate-900 rounded-lg p-3">
              <div className="text-slate-400">Margin of Safety</div>
              <div className="text-emerald-300 font-bold mt-1">
                {comp.scenarios?.margin_of_safety !== null && comp.scenarios?.margin_of_safety !== undefined
                  ? fmtPct(comp.scenarios.margin_of_safety)
                  : '—'}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// --- DataQualityPage.tsx ---

export function DataQualityPage() {
  const { data, isLoading } = useQuery({
    queryKey: ['dataQuality'],
    queryFn: () => endpoints.dataQuality(),
  });
  const { data: sysStatus } = useQuery({
    queryKey: ['systemStatus'],
    queryFn: () => endpoints.systemStatus(),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading Data Quality &amp; Provenance Diagnostics...</div>;
  const lm = sysStatus?.live_monitor;
  const df = sysStatus?.data_freshness;
  const recentRuns: any[] = sysStatus?.recent_pipeline_runs || [];
  const pendingFilings: any[] = sysStatus?.new_filings_pending || [];
  const syncFailed = Boolean(df?.last_run_failed || df?.last_run_status === 'FAILED' || df?.last_run_status === 'INTERRUPTED');
  const syncPartial = df?.last_run_status === 'PARTIAL_FAILURE' || (lm?.tickers_failed ?? 0) > 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white">Data Quality, OCR Coverage &amp; Invariant Audit</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Full pipeline telemetry across {(data?.company_coverage || []).reduce((acc: number, c: any) => acc + (Number(c.pdfs_scanned) || 0), 0) || data?.ingestion_logs_total || 0} official PSX PDF filings ({data?.validation_status_counts?.VERIFIED ?? 0} VERIFIED / {data?.validation_status_counts?.REVIEW_REQUIRED ?? 0} REVIEW_REQUIRED / {data?.validation_status_counts?.REJECTED ?? 0} REJECTED statements)
        </p>
      </div>

      {/* KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 font-mono">
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Persisted Statements</div>
          <div className="text-2xl font-bold text-white mt-1">{data?.statements_total ?? 0}</div>
        </div>
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Normalized Line Items</div>
          <div className="text-2xl font-bold text-emerald-400 mt-1">{data?.line_items_total ?? 0}</div>
        </div>
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">PDF Extraction Logs</div>
          <div className="text-2xl font-bold text-white mt-1">{data?.ingestion_logs_total ?? 0}</div>
        </div>
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-4">
          <div className="text-xs text-slate-400">Golden Set Candidates</div>
          <div className="text-2xl font-bold text-amber-300 mt-1">{data?.golden_set?.record_count ?? 0}</div>
          <div className="text-[10px] text-slate-400 mt-0.5">{data?.golden_set?.status}</div>
        </div>
      </div>

      {/* Live PSX Market Sync & PUCARS Filing Monitor Checkpoint */}
      {(lm || df) && (
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-white">
                Automated PSX Market Sync &amp; PUCARS Filing Monitor ({sysStatus?.db_backend?.toUpperCase() || 'DB'})
              </h2>
              <p className="text-[11px] font-mono text-slate-400 mt-0.5">
                Synced {lm?.tickers_succeeded ?? 'N/A'}/{lm?.tickers_targeted ?? 30} tickers | Dual-source matches (&le;2%): {lm?.dual_source_matches_within_2pct ?? 'N/A'}/{lm?.tickers_targeted ?? 30} | Duplicates prevented: {lm?.duplicates_prevented ?? 0} | Price Lag: {df?.price_lag_calendar_days ?? lm?.price_lag_calendar_days ?? 'N/A'}d (Latest {df?.latest_price_date || lm?.latest_db_price_date || 'N/A'})
              </p>
              <p className="text-[10px] font-mono text-slate-500 mt-0.5">
                Last Successful Sync (UTC): {df?.last_successful_sync_utc || 'None recorded'} | Latest Run Status: {df?.last_run_status || 'UNKNOWN'}
              </p>
            </div>
            <span className={`px-2.5 py-1 rounded text-[11px] font-mono border ${
              syncFailed
                ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                : syncPartial
                  ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                  : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
            }`}>
              {syncFailed
                ? `SYNC ${df?.last_run_status || 'FAILED'}`
                : syncPartial
                  ? `${lm?.tickers_failed ?? 0} TICKERS FAILED`
                  : 'MONITOR HEALTHY'}
            </span>
          </div>
          {syncFailed && (
            <div className="bg-rose-500/10 border border-rose-500/30 rounded-lg p-3 text-xs font-mono text-rose-200">
              Latest sync run did not complete cleanly ({df?.last_run_status}). Displayed figures reflect the last verified database state prior to failure.
            </div>
          )}
          {recentRuns.length > 0 && (
            <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-1 text-[11px] font-mono text-slate-300">
              <div className="text-slate-400">Recent Persisted Pipeline Executions ({recentRuns.length}):</div>
              {recentRuns.slice(0, 4).map((r: any) => (
                <div key={r.run_id} className="flex flex-wrap justify-between gap-2 border-t border-slate-800/60 pt-1">
                  <span>{r.run_id} [{r.trigger_source}]</span>
                  <span className={r.status === 'SUCCESS' ? 'text-emerald-400' : r.status === 'PARTIAL_FAILURE' ? 'text-amber-300' : 'text-rose-400'}>
                    {r.status} ({r.tickers_succeeded}/{r.tickers_succeeded + r.tickers_failed} ok, +{r.new_prices_inserted} px)
                  </span>
                </div>
              ))}
            </div>
          )}
          {pendingFilings.length > 0 && (
            <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5 text-xs">
              <div className="font-mono text-[11px] text-amber-300">
                Un-Ingested Official PSX PUCARS Filings Detected ({pendingFilings.length}):
              </div>
              {pendingFilings.slice(0, 8).map((pf: any, idx: number) => (
                <div key={idx} className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-slate-300 border-t border-slate-800/60 pt-1">
                  <span>
                    <strong className="text-emerald-300">{pf.ticker}</strong> [{pf.category}] {pf.announcement_date} &mdash; {pf.title}
                  </span>
                  {pf.pdf_url && (
                    <a href={pf.pdf_url} target="_blank" rel="noreferrer" className="text-sky-400 hover:underline shrink-0">
                      PSX PDF
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Company Coverage Table */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white mb-3">Statement Coverage &amp; Invariants by Company</h2>
        <div className="overflow-x-auto max-h-96">
          <table className="w-full text-xs font-mono">
            <thead>
              <tr className="text-slate-400 border-b border-slate-800 text-left">
                <th className="py-2">Ticker</th>
                <th className="py-2 text-right">PDFs</th>
                <th className="py-2 text-right">Stmts</th>
                <th className="py-2">Fiscal Years</th>
                <th className="py-2 text-right">Passed</th>
                <th className="py-2 text-right">Warnings</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {(data?.company_coverage || []).map((c: any) => (
                <tr key={c.ticker} className="hover:bg-slate-800/40">
                  <td className="py-2 text-emerald-300 font-semibold">{c.ticker}</td>
                  <td className="py-2 text-right">{c.pdfs_scanned}</td>
                  <td className="py-2 text-right">{c.statements_persisted}</td>
                  <td className="py-2 text-slate-300">{(c.years_covered || []).join(', ') || 'None'}</td>
                  <td className="py-2 text-right text-emerald-400">{c.invariants_passed}</td>
                  <td className="py-2 text-right text-amber-300">{c.invariants_warnings}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Data Quality Issues Log */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
        <h2 className="text-sm font-semibold text-white mb-3">Recent Data Quality &amp; Scale Audit Log</h2>
        <div className="overflow-x-auto max-h-80">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-slate-400 border-b border-slate-800 text-left">
                <th className="py-2">Entity</th>
                <th className="py-2">Issue Type</th>
                <th className="py-2">Severity</th>
                <th className="py-2">Description</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {(data?.issues || []).slice(0, 60).map((i: any) => (
                <tr key={i.id}>
                  <td className="py-2 font-mono text-white">{i.entity_id}</td>
                  <td className="py-2 font-mono text-slate-300">{i.issue_type}</td>
                  <td className="py-2 font-mono">
                    <span className={i.severity === 'WARNING' ? 'text-amber-300' : 'text-sky-300'}>
                      {i.severity}
                    </span>
                  </td>
                  <td className="py-2 text-slate-400">{i.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

// --- MethodologyPage.tsx ---

export function MethodologyPage() {
  const { data: macro } = useQuery({
    queryKey: ['macro'],
    queryFn: endpoints.marketMacro,
  });

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-xl font-bold text-white">Methodology, Formulas &amp; Clean-Room Limitations</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Full documentation of valuation rules, Pakistan risk parameters, Shariah screening thresholds, and honest system boundaries
        </p>
      </div>

      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-3 text-xs text-slate-300 leading-relaxed">
        <h2 className="text-sm font-semibold text-white">1. Cost of Capital &amp; Pakistan Sovereign Adjustments</h2>
        <p>
          Cost of Equity (Ke) uses CAPM augmented with Damodaran Pakistan Country Risk Premium (CRP):{' '}
          <code className="text-emerald-300">Ke = Rf + &beta;_Blume &times; ERP + CRP</code>. Current persisted assumptions:{' '}
          Rf = {fmtPct(macro?.risk_free_rate ?? 0.1285, 2)}, ERP = {fmtPct(macro?.equity_risk_premium ?? 0.065, 2)}, CRP ={' '}
          {fmtPct(macro?.country_risk_premium ?? 0.04, 2)}, Terminal Growth hard cap &le; 3.5%.
        </p>
        <p>
          WACC applies exclusively to non-bank corporates and is strictly floored at the <strong>Pakistan Sovereign Benchmark (Rf + 100bps = 13.85%)</strong> so heavily leveraged energy/utility firms cannot receive a discount rate below Pakistan government bonds. One-off single-year tax credits (&lt;15% when trailing 3&ndash;5Y median &ge;25%) are normalized to the multi-year ICAP median. For{' '}
          <strong>Commercial &amp; Islamic Banks (MEBL)</strong>, Debt is an operating raw material; therefore WACC is omitted{' '}
          (<code>None</code>) and valuation relies strictly on Ohlson Residual Income (RIM), Justified P/B, and 2-Stage DDM using Ke.
        </p>
      </div>

      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-3 text-xs text-slate-300 leading-relaxed">
        <h2 className="text-sm font-semibold text-white">2. Circular Debt Haircuts &amp; Decision-Readiness vs. Valuation Stance</h2>
        <p>
          E&amp;P, Power, OMC, and Gas Utility companies operating in Pakistan&apos;s inter-corporate circular debt chain receive explicit
          excess-receivables haircuts in DCF Equity Bridge calculations above sector DSO norms (60d OMC/Gas, 90d Power/E&amp;P):{' '}
          <strong>40% Bear / 30% Base / 15% Bull</strong> deducted directly from Equity Value.
        </p>
        <p>
          <strong>Decision Readiness (TRADE_READY vs. RESEARCH_ONLY) is strictly separate from Valuation Stance:</strong>{' '}
          <code>TRADE_READY</code> confirms all 6 objective gates pass (verified fresh BS/PL/CF filings, zero blocked scale anomalies, fresh exchange price, &ge;2 converged independent valuation models, PSX liquidity ADV &ge; PKR 25M &amp; free float &ge; 10%, and determinable Shariah screen). It is <strong>not</strong> a buy recommendation &mdash; a TRADE_READY stock can be <em>Potentially Overvalued</em>.
        </p>
      </div>

      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-3 text-xs text-slate-300 leading-relaxed">
        <h2 className="text-sm font-semibold text-white">3. Meezan / PSX KMI-30 Shariah Screening &amp; Purification</h2>
        <ul className="list-disc pl-5 space-y-1">
          <li>Halal core business exclusion of conventional banking, conventional insurance, tobacco, and liquor.</li>
          <li>Interest-Bearing Debt / Total Assets &lt; 37%.</li>
          <li>Non-Compliant Investments / Total Assets &lt; 33%.</li>
          <li>Non-Compliant Income / Gross Revenue &lt; 5% (used as the charitable dividend purification factor).</li>
          <li>Illiquid Assets / Total Assets &gt; 25%.</li>
          <li>Market Share Price &gt; Net Liquid Assets per Share (NLAPS).</li>
        </ul>
      </div>

      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-3 text-xs text-slate-300 leading-relaxed">
        <h2 className="text-sm font-semibold text-white">4. 8-Pillar Quantitative Ranking Weights (PSX-Calibrated)</h2>
        <p>
          Cross-sectional percentile scores (5th–95th percentile winsorized) combine 8 pillars with dynamic missing-pillar
          re-normalization (never zero-imputing unavailable metrics):
        </p>
        <ul className="list-disc pl-5 space-y-1">
          <li><strong>Cash Flow Quality (20%)</strong> — Primary reality check against PSX circular debt and accrual-inflated earnings.</li>
          <li><strong>Growth (20%)</strong> — Captures compounding revenue and earnings trajectory over stagnant low-P/E traps.</li>
          <li><strong>Value (16%)</strong> — Anchors ranking with verified Margin of Safety and Earnings Yield without overriding growth.</li>
          <li><strong>Quality (14%)</strong> — ROE, ROA, and Piotroski F-Score balanced to avoid double-counting Cash Flow &amp; Solvency.</li>
          <li><strong>Momentum (10%)</strong> — Split- and dividend-adjusted 6M/12M returns complementing growth and filtering falling knives.</li>
          <li><strong>Balance Sheet Health (7%)</strong> — Debt/Equity, Current Ratio, and Altman Z&apos;-Score (KMI-30 pre-screens solvency).</li>
          <li><strong>Dividend Sustainability (7%)</strong> — Respects PSX income culture without penalizing cash-retaining compounders.</li>
          <li><strong>Low Volatility (6%)</strong> — Inverse annualized volatility and beta without overly penalizing high-beta compounders.</li>
        </ul>
      </div>

      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-3 text-xs text-slate-300 leading-relaxed">
        <h2 className="text-sm font-semibold text-white">5. Anti-Lookahead &amp; Clean-Room Limitations</h2>
        <ul className="list-disc pl-5 space-y-1">
          <li>ML walk-forward features enforce <code>filing_date &le; signal_date</code> with purged + 45-day embargo CV folds.</li>
          <li>No external private caches or legacy datasets were imported; all PDFs under <code>Reports/</code> were freshly processed.</li>
          <li>Scanned historical PDFs processed with Tesseract v5 OCR or Comparative Prior-Year extraction are tagged explicitly in Provenance.</li>
          <li>This platform provides educational quantitative equity research and is not licensed PSX investment advice.</li>
        </ul>
      </div>
    </div>
  );
}
