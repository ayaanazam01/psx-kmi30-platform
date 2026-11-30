import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { classificationBadge, endpoints, fmtNum, fmtPKR, fmtPKRCompact, fmtPct } from '../api/client';

const PRESET_GROUPS = [
  { label: 'Cement Peers', tickers: ['LUCK', 'DGKC', 'FCCL', 'MLCF'] },
  { label: 'Oil & Gas E&P', tickers: ['OGDC', 'PPL', 'MARI'] },
  { label: 'Fertilizers', tickers: ['FFC', 'EFERT', 'ENGROH'] },
  { label: 'Auto Assemblers', tickers: ['SAZEW', 'HCAR', 'GAL', 'GHNI'] },
];

export default function PeerComparisonPage() {
  const [inputStr, setInputStr] = useState('LUCK,DGKC,FCCL,MLCF');
  const [activeTickers, setActiveTickers] = useState(['LUCK', 'DGKC', 'FCCL', 'MLCF']);

  const { data, isLoading } = useQuery({
    queryKey: ['compare', activeTickers.join(',')],
    queryFn: () => endpoints.compare(activeTickers),
  });

  const applyInput = () => {
    const parsed = inputStr
      .split(',')
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean)
      .slice(0, 8);
    if (parsed.length) setActiveTickers(parsed);
  };

  const companies = data?.companies || [];

  const metricRows = [
    { key: 'price_pkr', label: 'Market Price (PKR)', fmt: (c: any) => fmtNum(c.price_pkr) },
    { key: 'market_cap_pkr', label: 'Market Cap', fmt: (c: any) => fmtPKRCompact(c.market_cap_pkr) },
    { key: 'psx_pe_ttm', label: 'PSX P/E (TTM)', fmt: (c: any) => (c.psx_pe_ttm ? `${fmtNum(c.psx_pe_ttm)}x` : 'N/A') },
    { key: 'base_intrinsic_pkr', label: 'Base Fair Value (PKR)', fmt: (c: any) => fmtPKR(c.fair_value ?? c.base_intrinsic_pkr) },
    { key: 'margin_of_safety', label: 'Margin of Safety', fmt: (c: any) => (c.margin_of_safety !== null && c.margin_of_safety !== undefined ? fmtPct(c.margin_of_safety) : '—') },
    { key: 'composite_score', label: 'Quant Score (0-100)', fmt: (c: any) => fmtNum(c.composite_score, 1) },
    { key: 'roe', label: 'Return on Equity', fmt: (c: any) => fmtPct(c.metrics?.roe) },
    { key: 'roa', label: 'Return on Assets', fmt: (c: any) => fmtPct(c.metrics?.roa) },
    { key: 'gross_profit_margin', label: 'Gross Margin', fmt: (c: any) => fmtPct(c.metrics?.gross_profit_margin) },
    { key: 'net_profit_margin', label: 'Net Profit Margin', fmt: (c: any) => fmtPct(c.metrics?.net_profit_margin) },
    { key: 'current_ratio', label: 'Current Ratio', fmt: (c: any) => (c.metrics?.current_ratio ? `${fmtNum(c.metrics.current_ratio)}x` : 'N/A') },
    { key: 'debt_to_equity', label: 'Debt / Equity', fmt: (c: any) => (c.metrics?.debt_to_equity !== null && c.metrics?.debt_to_equity !== undefined ? `${fmtNum(c.metrics.debt_to_equity)}x` : 'N/A') },
    { key: 'cfo_to_net_income', label: 'CFO / Net Income', fmt: (c: any) => (c.metrics?.cfo_to_net_income ? `${fmtNum(c.metrics.cfo_to_net_income)}x` : 'N/A') },
    { key: 'piotroski_f_score', label: 'Piotroski F-Score', fmt: (c: any) => (c.metrics?.piotroski_f_score !== null && c.metrics?.piotroski_f_score !== undefined ? `${c.metrics.piotroski_f_score}/9` : 'N/A') },
  ];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-white">Multi-Company Peer Comparison Matrix</h1>
        <p className="text-xs text-slate-400 mt-0.5">Compare up to 8 KMI-30 equities across multiples, profitability, leverage, and valuation</p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <input
          value={inputStr}
          onChange={(e) => setInputStr(e.target.value)}
          className="bg-[#111827] border border-slate-700 rounded-lg px-3 py-2 text-xs font-mono text-white w-64"
          placeholder="LUCK,DGKC,MLCF"
        />
        <button onClick={applyInput} className="px-4 py-2 rounded-lg bg-emerald-500 text-slate-950 font-semibold text-xs hover:bg-emerald-400">
          Compare
        </button>
        {PRESET_GROUPS.map((g) => (
          <button
            key={g.label}
            onClick={() => {
              setInputStr(g.tickers.join(','));
              setActiveTickers(g.tickers);
            }}
            className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-300 hover:text-white"
          >
            {g.label}
          </button>
        ))}
      </div>

      {isLoading ? (
        <div className="p-8 text-slate-400 font-mono text-sm">Comparing peers...</div>
      ) : (
        <div className="bg-[#111827] border border-slate-800 rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-slate-900/90 text-slate-400 border-b border-slate-800 text-left">
                  <th className="px-4 py-3">Metric</th>
                  {companies.map((c: any) => (
                    <th key={c.ticker} className="px-4 py-3 text-right font-mono text-white">
                      {c.ticker}
                      <div className="text-[10px] font-sans text-slate-400">{c.sector_name}</div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                <tr>
                  <td className="px-4 py-2.5 text-slate-300 font-medium">Valuation Signal</td>
                  {companies.map((c: any) => (
                    <td key={c.ticker} className="px-4 py-2.5 text-right">
                      <span className={`px-2 py-0.5 text-[10px] rounded border ${classificationBadge(c.classification)}`}>
                        {c.classification}
                      </span>
                    </td>
                  ))}
                </tr>
                {metricRows.map((row) => (
                  <tr key={row.key} className="hover:bg-slate-800/40">
                    <td className="px-4 py-2.5 text-slate-300">{row.label}</td>
                    {companies.map((c: any) => (
                      <td key={c.ticker} className="px-4 py-2.5 text-right font-mono text-white">
                        {row.fmt(c)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
