import { useQuery } from '@tanstack/react-query';
import { endpoints, fmtPct } from '../api/client';

export default function MethodologyPage() {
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
