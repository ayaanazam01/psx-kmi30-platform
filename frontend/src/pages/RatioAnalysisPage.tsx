import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ShieldCheck, ShieldAlert } from 'lucide-react';
import { endpoints, fmtNum, fmtPct, fmtPKRCompact } from '../api/client';

const CATEGORIES = ['PROFITABILITY', 'LIQUIDITY', 'LEVERAGE', 'EFFICIENCY', 'GROWTH', 'CASH_FLOW', 'DIVIDEND'];

export default function RatioAnalysisPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();
  const [cat, setCat] = useState('PROFITABILITY');
  const [divReceived, setDivReceived] = useState<number>(10000);

  const { data, isLoading } = useQuery({
    queryKey: ['ratios', ticker],
    queryFn: () => endpoints.ratios(ticker),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading {ticker} Ratios &amp; Shariah Scorecard...</div>;

  const years: number[] = data?.years || [];
  const rows: any[] = data?.categories?.[cat] || [];
  const latestShariah = data?.shariah_history?.[0];
  const purFactor = latestShariah?.purification_factor ?? 0;
  const purAmount = divReceived * purFactor;

  const formatMetricVal = (unit: string, v: number | null) => {
    if (v === null || v === undefined) return 'N/A';
    if (unit === 'RATIO' && Math.abs(v) <= 5) return `${(v * 100).toFixed(2)}%`;
    if (unit === 'PKR') return fmtPKRCompact(v);
    if (unit === 'DAYS') return `${fmtNum(v, 1)} d`;
    return fmtNum(v, 2);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white">Fundamental Ratios &amp; Shariah Screening &mdash; {ticker}</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Multi-year ratio decomposition ({data?.selected_basis || 'N/A'}) and KMI-30 6-point Islamic compliance screening
        </p>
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
                      return (
                        <td
                          key={y}
                          title={cell?.status_reason || ''}
                          className="px-4 py-2.5 text-right font-mono"
                        >
                          {cell && cell.is_applicable ? (
                            <span className={cell.value !== null ? 'text-white' : 'text-slate-500'}>
                              {formatMetricVal(m.unit, cell.value)}
                            </span>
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

      {/* KMI-30 Shariah Scorecard + Purification Calculator */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-[#111827] border border-slate-800 rounded-xl p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-white">KMI-30 Six-Point Shariah Scorecard (FY{latestShariah?.fiscal_year || 'N/A'})</h2>
            {latestShariah ? (
              <span
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-mono border ${
                  latestShariah.is_compliant
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                    : 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                }`}
              >
                {latestShariah.is_compliant ? <ShieldCheck className="w-3.5 h-3.5" /> : <ShieldAlert className="w-3.5 h-3.5" />}
                {latestShariah.is_compliant ? 'SHARIAH COMPLIANT' : 'SCREEN FLAGGED'}
              </span>
            ) : (
              <span className="text-xs text-slate-500">Unscreened</span>
            )}
          </div>

          {latestShariah ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              {[
                { name: '1. Core Business Halal', ratio: latestShariah.core_business_compliant ? 'Halal' : 'Prohibited', limit: 'Allowed Activity', pass: latestShariah.core_business_compliant },
                { name: '2. Interest-Bearing Debt / Assets', ratio: fmtPct(latestShariah.debt_to_assets, 2), limit: '< 37.0%', pass: latestShariah.debt_screen_passed },
                { name: '3. Non-Compliant Inv. / Assets', ratio: fmtPct(latestShariah.non_compliant_investments_ratio, 2), limit: '< 33.0%', pass: latestShariah.investments_screen_passed },
                { name: '4. Non-Compliant Income / Rev', ratio: fmtPct(latestShariah.non_compliant_income_ratio, 2), limit: '< 5.0%', pass: latestShariah.income_screen_passed },
                { name: '5. Illiquid Assets / Total Assets', ratio: fmtPct(latestShariah.illiquid_to_assets_ratio, 2), limit: '> 25.0%', pass: latestShariah.illiquid_screen_passed },
                { name: '6. Market Price > NLAPS', ratio: `${fmtNum(latestShariah.market_price)} vs ${fmtNum(latestShariah.net_liquid_assets_per_share)}`, limit: 'Price > NLAPS', pass: latestShariah.price_to_nlaps_passed },
              ].map((s) => (
                <div key={s.name} className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 flex items-center justify-between">
                  <div>
                    <div className="text-slate-200 font-medium">{s.name}</div>
                    <div className="text-[11px] text-slate-500 font-mono mt-0.5">
                      Observed: {s.ratio} | Threshold: {s.limit}
                    </div>
                  </div>
                  <span className={`px-2 py-0.5 rounded text-[10px] font-mono ${s.pass ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'}`}>
                    {s.pass ? 'PASS' : 'FAIL'}
                  </span>
                </div>
              ))}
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
