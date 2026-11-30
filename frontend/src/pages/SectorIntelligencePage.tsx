import { useQuery } from '@tanstack/react-query';
import { endpoints, fmtNum, fmtPKRCompact, fmtPct } from '../api/client';

export default function SectorIntelligencePage() {
  const { data, isLoading } = useQuery({
    queryKey: ['sectors'],
    queryFn: endpoints.sectors,
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading Sector Intelligence...</div>;

  const sectors = data?.sectors || [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white">Pakistan KMI-30 Sector Intelligence</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Sector valuation frameworks, macro &amp; circular-debt sensitivities, and empirical peer medians across {sectors.length} active sectors
        </p>
      </div>

      <div className="space-y-4">
        {sectors.map((s: any) => (
          <div key={s.sector_code} className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-slate-800 pb-3">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-bold text-white">{s.sector_name}</h2>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                    {s.valuation_model_preference}
                  </span>
                  {s.circular_debt_exposed && (
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                      Circular Debt Exposed
                    </span>
                  )}
                </div>
                <div className="text-xs text-slate-400 mt-1">
                  Constituents ({s.constituent_count}): {(s.peers || []).map((p: any) => p.ticker).join(', ')}
                </div>
              </div>
              <div className="text-right font-mono text-xs">
                <div className="text-white font-semibold">{fmtPKRCompact(s.total_market_cap_pkr)}</div>
                <div className="text-slate-400">Weight: {fmtNum(s.total_index_weight_pct)}%</div>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-6 gap-3 text-xs font-mono">
              <div className="bg-slate-900/70 rounded p-2.5">
                <div className="text-slate-400 text-[10px]">Median P/E</div>
                <div className="text-white font-semibold mt-0.5">{s.medians?.pe_ttm ? `${fmtNum(s.medians.pe_ttm)}x` : 'N/A'}</div>
              </div>
              <div className="bg-slate-900/70 rounded p-2.5">
                <div className="text-slate-400 text-[10px]">Median ROE</div>
                <div className="text-white font-semibold mt-0.5">{fmtPct(s.medians?.roe)}</div>
              </div>
              <div className="bg-slate-900/70 rounded p-2.5">
                <div className="text-slate-400 text-[10px]">Median Gross Mrg</div>
                <div className="text-white font-semibold mt-0.5">{fmtPct(s.medians?.gross_margin)}</div>
              </div>
              <div className="bg-slate-900/70 rounded p-2.5">
                <div className="text-slate-400 text-[10px]">Median Net Mrg</div>
                <div className="text-white font-semibold mt-0.5">{fmtPct(s.medians?.net_margin)}</div>
              </div>
              <div className="bg-slate-900/70 rounded p-2.5">
                <div className="text-slate-400 text-[10px]">Median D/E</div>
                <div className="text-white font-semibold mt-0.5">{s.medians?.debt_to_equity !== null && s.medians?.debt_to_equity !== undefined ? `${fmtNum(s.medians.debt_to_equity)}x` : 'N/A'}</div>
              </div>
              <div className="bg-slate-900/70 rounded p-2.5">
                <div className="text-slate-400 text-[10px]">Median Div Yield</div>
                <div className="text-white font-semibold mt-0.5">{fmtPct(s.medians?.dividend_yield)}</div>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div>
                <div className="text-slate-400 font-semibold mb-1">Key Sector Drivers</div>
                <ul className="list-disc pl-4 text-slate-300 space-y-0.5">
                  {(s.domain_profile?.key_drivers || []).map((d: string, i: number) => <li key={i}>{d}</li>)}
                </ul>
              </div>
              <div>
                <div className="text-slate-400 font-semibold mb-1">Pakistan Macro Sensitivities</div>
                <div className="space-y-1 text-slate-300">
                  {Object.entries(s.domain_profile?.macro_sensitivities || {}).map(([k, v]) => (
                    <div key={k}>
                      <span className="font-mono text-emerald-300">{k}:</span> {String(v)}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
