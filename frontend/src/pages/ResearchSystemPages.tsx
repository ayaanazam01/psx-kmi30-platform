/* ML Research Lab, Equity Research Reports, Data Quality & Methodology Pages */

import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { AlertCircle, CheckCircle2, FlaskConical, Download, FileText } from 'lucide-react';
import { endpoints, fmtNum, fmtPKR, fmtPct, apiUrl } from '../api/client';
import { useParams } from 'react-router-dom';

// --- MLResearchPage.tsx ---

export function MLResearchPage() {
  const { data, isLoading } = useQuery({
    queryKey: ['mlExperiments'],
    queryFn: endpoints.mlExperiments,
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading ML Experiment Lab...</div>;

  const experiments = data?.experiments || [];
  const baselines = data?.baselines || {};
  const bestModel = experiments[0];
  const featData = Object.entries(bestModel?.feature_importance || {}).map(([name, val]) => ({
    feature: name,
    importance: Number(val),
  }));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white flex items-center gap-2">
          <FlaskConical className="w-5 h-5 text-emerald-400" /> Point-in-Time Machine Learning Research Lab
        </h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Purged walk-forward cross-validation (filing_date &le; signal_date, 45d embargo, 35bps tx cost) vs mandatory simple baselines
        </p>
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
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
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
                <th className="px-4 py-3">Validation Scheme</th>
                <th className="px-4 py-3 text-right">Samples</th>
                <th className="px-4 py-3 text-right">Folds</th>
                <th className="px-4 py-3 text-right">Mean Spearman IC</th>
                <th className="px-4 py-3 text-right">IC IR</th>
                <th className="px-4 py-3 text-right">OOS RMSE</th>
                <th className="px-4 py-3 text-right">Net OOS Sharpe</th>
                <th className="px-4 py-3 text-center">Beats Baselines?</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60 font-mono">
              {experiments.map((m: any) => (
                <tr key={m.run_id} className="hover:bg-slate-800/40">
                  <td className="px-4 py-2.5 text-white font-semibold">{m.model_name}</td>
                  <td className="px-4 py-2.5 font-sans text-slate-300">{m.validation_scheme}</td>
                  <td className="px-4 py-2.5 text-right">{m.n_samples}</td>
                  <td className="px-4 py-2.5 text-right">{m.n_folds}</td>
                  <td className="px-4 py-2.5 text-right">{fmtNum(m.mean_spearman_ic, 4)}</td>
                  <td className="px-4 py-2.5 text-right">{fmtNum(m.ic_ir, 3)}</td>
                  <td className="px-4 py-2.5 text-right">{fmtNum(m.oos_rmse, 4)}</td>
                  <td className="px-4 py-2.5 text-right text-emerald-300">{fmtNum(m.oos_sharpe_net, 3)}</td>
                  <td className="px-4 py-2.5 text-center">
                    <span
                      className={`px-2 py-0.5 rounded text-[10px] ${
                        m.beats_baseline ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'
                      }`}
                    >
                      {m.beats_baseline ? 'YES' : 'NO (NULL)'}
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
            <h2 className="text-lg font-bold text-white">{comp.name} ({ticker}) &mdash; Equity Research Preview</h2>
            <div className="text-xs text-slate-400 mt-1">
              Sector: {comp.sector_name} | Signal: {comp.valuation_classification} | Coverage FYs: {(comp.years_covered || []).join(', ')}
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

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading Data Quality &amp; Provenance Diagnostics...</div>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white">Data Quality, OCR Coverage &amp; Invariant Audit</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Full pipeline telemetry across 161 official PSX PDFs, balance-sheet identity checks, and golden-set audit candidates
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
          Rf = {fmtPct(macro?.risk_free_rate ?? 0.155)}, ERP = {fmtPct(macro?.equity_risk_premium ?? 0.065)}, CRP ={' '}
          {fmtPct(macro?.country_risk_premium ?? 0.04)}, Terminal Growth hard cap &le; 3.5%.
        </p>
        <p>
          WACC applies exclusively to non-bank industrial, energy, technology, consumer, and utility corporates. For{' '}
          <strong>Commercial &amp; Islamic Banks (MEBL)</strong>, Debt is an operating raw material; therefore WACC is omitted{' '}
          (<code>None</code>) and valuation relies strictly on Ohlson Residual Income (RIM), 2-Stage DDM, and Justified P/B using Ke.
        </p>
      </div>

      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-3 text-xs text-slate-300 leading-relaxed">
        <h2 className="text-sm font-semibold text-white">2. Circular Debt &amp; Energy Chain Haircuts</h2>
        <p>
          E&amp;P, Power, and Gas Utility companies operating in Pakistan&apos;s inter-corporate circular debt chain receive explicit
          trade-receivable haircuts in DCF Equity Bridge calculations: <strong>30% Bear / 20% Base / 10% Bull</strong> deducted
          directly from Equity Value.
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
