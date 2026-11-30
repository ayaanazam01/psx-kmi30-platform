import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Sliders } from 'lucide-react';
import { endpoints, fmtNum, fmtPKR, fmtPct, fmtUpsidePct } from '../api/client';
import { ModelBreakdownCards, ValuationHeaderCard } from '../components/ValuationComponents';

export default function ValuationModelsPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();

  const { data, isLoading } = useQuery({
    queryKey: ['valuation', ticker],
    queryFn: () => endpoints.valuation(ticker),
  });

  const [rf, setRf] = useState(0.155);
  const [beta, setBeta] = useState(1.0);
  const [g1, setG1] = useState(0.08);
  const [tg, setTg] = useState(0.025);
  const [haircut, setHaircut] = useState(0.0);
  const [simResult, setSimResult] = useState<any>(null);

  useEffect(() => {
    setSimResult(null);
    const p = data?.parameters as Record<string, any> | null | undefined;
    if (p) {
      setRf(Number(p.risk_free_rate ?? 0.155));
      setBeta(Number(p.beta_adjusted ?? 1.0));
      setTg(Number(data?.terminal_growth_rate ?? 0.025));
      setHaircut(Number(p.circular_debt_detail?.haircut_lambda ?? data?.circular_debt_detail?.haircut_rate ?? 0.0));
    }
  }, [data, ticker]);

  const simMutation = useMutation({
    mutationFn: () =>
      endpoints.simulateValuation(ticker, {
        risk_free_rate: rf,
        beta_adjusted: beta,
        stage1_growth: g1,
        terminal_growth: tg,
        circular_debt_haircut: haircut,
      }),
    onSuccess: (res) => setSimResult(res),
  });

  if (isLoading) {
    return <div className="p-8 text-slate-400 font-mono text-sm">Loading {ticker} Valuation Engine...</div>;
  }
  if (!data) {
    return (
      <div className="bg-[#111827] border border-slate-800 rounded-xl p-6 text-slate-300 text-sm">
        Valuation unavailable for {ticker}.
      </div>
    );
  }

  const isBlocked = data.valuation_status === 'INSUFFICIENT_VERIFIED_DATA' || data.fair_value === null;
  const sens = simResult?.models?.sensitivity || data.sensitivity;

  return (
    <div className="space-y-6">
      <ValuationHeaderCard data={data} />

      <ModelBreakdownCards models={data.models} />

      {!isBlocked && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                <Sliders className="w-4 h-4 text-emerald-400" /> Interactive Valuation Simulator
              </h2>
              <button
                onClick={() => simMutation.mutate()}
                disabled={simMutation.isPending}
                className="px-3 py-1.5 rounded-lg bg-emerald-500 text-slate-950 font-semibold text-xs hover:bg-emerald-400"
              >
                {simMutation.isPending ? 'Computing...' : 'Recalculate Live'}
              </button>
            </div>

            <div className="space-y-3 text-xs font-mono">
              <div>
                <div className="flex justify-between text-slate-300">
                  <span>SBP Risk-Free Rate (Rf)</span>
                  <span>{(rf * 100).toFixed(1)}%</span>
                </div>
                <input type="range" min={0.08} max={0.25} step={0.005} value={rf} onChange={(e) => setRf(Number(e.target.value))} className="w-full accent-emerald-400" />
              </div>
              <div>
                <div className="flex justify-between text-slate-300">
                  <span>Blume Adjusted Beta</span>
                  <span>{beta.toFixed(2)}</span>
                </div>
                <input type="range" min={0.4} max={1.8} step={0.05} value={beta} onChange={(e) => setBeta(Number(e.target.value))} className="w-full accent-emerald-400" />
              </div>
              <div>
                <div className="flex justify-between text-slate-300">
                  <span>Stage-1 Annual Growth</span>
                  <span>{(g1 * 100).toFixed(1)}%</span>
                </div>
                <input type="range" min={-0.05} max={0.18} step={0.01} value={g1} onChange={(e) => setG1(Number(e.target.value))} className="w-full accent-emerald-400" />
              </div>
              <div>
                <div className="flex justify-between text-slate-300">
                  <span>Terminal Growth (Hard Cap &le; 3.5%)</span>
                  <span>{(tg * 100).toFixed(1)}%</span>
                </div>
                <input type="range" min={0.01} max={0.035} step={0.005} value={tg} onChange={(e) => setTg(Number(e.target.value))} className="w-full accent-emerald-400" />
              </div>
              <div>
                <div className="flex justify-between text-slate-300">
                  <span>Circular Debt Receivables Haircut</span>
                  <span>{(haircut * 100).toFixed(0)}%</span>
                </div>
                <input type="range" min={0.0} max={0.5} step={0.05} value={haircut} onChange={(e) => setHaircut(Number(e.target.value))} className="w-full accent-emerald-400" />
              </div>
            </div>

            {simResult && (
              <div className="bg-emerald-500/10 border border-emerald-500/30 rounded-lg p-4 flex items-center justify-between font-mono text-xs">
                <div>
                  <div className="text-slate-400">Simulated Composite Fair Value</div>
                  <div className="text-xl font-bold text-emerald-300 mt-1">
                    {fmtPKR(simResult.fair_value)}
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-slate-300">Upside: {fmtUpsidePct(simResult.upside_pct)} | MoS: {fmtPct(simResult.margin_of_safety)}</div>
                  <div className="text-slate-400">Ke: {fmtPct(simResult.ke)}</div>
                </div>
              </div>
            )}
          </div>

          <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
            <h2 className="text-sm font-semibold text-white mb-3">
              5&times;5 Sensitivity Matrix (WACC vs. Terminal Growth)
            </h2>
            {!sens ? (
              <div className="text-xs text-slate-400">
                Sensitivity matrix applies to DCF_FCFF industrial/energy companies (Banks use Residual Income + Justified P/B + DDM).
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs font-mono">
                  <thead>
                    <tr className="text-slate-400 border-b border-slate-800">
                      <th className="py-2 text-left">WACC \ g</th>
                      {sens.terminal_growth_values.map((g: number) => (
                        <th key={g} className="py-2 text-right">
                          {(g * 100).toFixed(1)}%
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {sens.wacc_values.map((w: number, rIdx: number) => (
                      <tr key={w}>
                        <td className="py-2 font-semibold text-emerald-300">{(w * 100).toFixed(1)}%</td>
                        {sens.matrix_pkr[rIdx].map((val: number | null, cIdx: number) => {
                          const abovePrice = val !== null && val > (data.current_price || 0);
                          return (
                            <td
                              key={cIdx}
                              className={`py-2 text-right ${
                                val === null
                                  ? 'text-slate-500'
                                  : abovePrice
                                    ? 'text-emerald-300'
                                    : 'text-rose-300'
                              }`}
                            >
                              {val === null ? '—' : fmtNum(val, 1)}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
