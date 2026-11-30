import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Search } from 'lucide-react';
import { classificationBadge, endpoints, fmtNum, fmtPKR, fmtPKRCompact, fmtPct } from '../api/client';
import { QualityStatusBadge } from '../components/ValuationComponents';

export default function ConstituentExplorerPage({ onSelectTicker }: { onSelectTicker: (t: string) => void }) {
  const [search, setSearch] = useState('');
  const [sectorFilter, setSectorFilter] = useState('ALL');

  const { data, isLoading } = useQuery({
    queryKey: ['universe'],
    queryFn: endpoints.universe,
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading KMI-30 Universe...</div>;

  const list = data?.constituents || [];
  const sectors: string[] = Array.from(new Set(list.map((c: any) => c.sector_name)));

  const filtered = list.filter((c: any) => {
    const q = search.trim().toLowerCase();
    const matchesQ = !q || c.ticker.toLowerCase().includes(q) || c.name.toLowerCase().includes(q);
    const matchesSec = sectorFilter === 'ALL' || c.sector_name === sectorFilter;
    return matchesQ && matchesSec;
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
                <th className="px-4 py-3 text-right">Weight %</th>
                <th className="px-4 py-3 text-right">Base Fair Val</th>
                <th className="px-4 py-3 text-right">MoS</th>
                <th className="px-4 py-3">Quality Gate</th>
                <th className="px-4 py-3">Classification</th>
                <th className="px-4 py-3 text-right">Rank</th>
                <th className="px-4 py-3 text-center">Years</th>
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
                  <td className="px-4 py-2.5 text-right font-mono">{fmtNum(c.index_weight_pct)}%</td>
                  <td className="px-4 py-2.5 text-right font-mono text-white">
                    {fmtPKR(c.fair_value ?? c.base_intrinsic_value_pkr)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono text-emerald-300">
                    {c.margin_of_safety !== null && c.margin_of_safety !== undefined ? fmtPct(c.margin_of_safety) : '—'}
                  </td>
                  <td className="px-4 py-2.5">
                    <QualityStatusBadge status={c.valuation_status} fiscalYearUsed={c.fiscal_year_used} compact />
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={`px-2 py-0.5 text-[10px] rounded border ${classificationBadge(c.classification)}`}>
                      {c.classification}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono">
                    {c.kmi30_rank ? `#${c.kmi30_rank}` : 'N/A'}
                  </td>
                  <td className="px-4 py-2.5 text-center font-mono text-slate-400">
                    {c.years_covered?.length ?? 0}y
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
