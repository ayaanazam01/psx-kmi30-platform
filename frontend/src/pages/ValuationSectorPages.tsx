/* Valuation Models, Peer Comparison & Sector Intelligence Pages */

import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Sliders } from 'lucide-react';
import { endpoints, fmtNum, fmtPKR, fmtPct, fmtUpsidePct, classificationBadge, fmtPKRCompact } from '../api/client';
import { ModelBreakdownCards, ReadinessGateChecklist, ValuationHeaderCard, TradeReadinessBadge } from '../components/ui';

// --- ValuationModelsPage.tsx ---

export function ValuationModelsPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();

  const { data, isLoading, isError } = useQuery({
    queryKey: ['valuation', ticker],
    queryFn: () => endpoints.valuation(ticker),
  });

  const [rf, setRf] = useState(0.1285);
  const [beta, setBeta] = useState(1.0);
  const [g1, setG1] = useState(0.08);
  const [tg, setTg] = useState(0.025);
  const [haircut, setHaircut] = useState(0.0);
  const [simResult, setSimResult] = useState<any>(null);

  useEffect(() => {
    setSimResult(null);
    const p = data?.parameters as Record<string, any> | null | undefined;
    if (p) {
      setRf(Number(p.risk_free_rate ?? 0.1285));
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
  if (isError || !data) {
    return (
      <div className="bg-[#111827] border border-slate-800 rounded-xl p-6 text-rose-300 text-sm">
        Valuation unavailable for {ticker}.
      </div>
    );
  }

  const isBlocked = data.valuation_status === 'INSUFFICIENT_VERIFIED_DATA' || data.fair_value === null;
  const sens = simResult?.models?.sensitivity || data.sensitivity;
  const vp = (data.parameters || {}) as Record<string, any>;
  const cycNorm = vp.cyclical_normalization as Record<string, any> | null | undefined;
  const taxMeta = vp.tax_meta as Record<string, any> | null | undefined;
  const macroProv = (data.macro_provenance || vp.macro_provenance || null) as Record<string, any> | null;

  return (
    <div className="space-y-6">
      <ValuationHeaderCard data={data} />

      {/* Stage 5/9 Trade-Readiness Gate Checklist + Independent Diagnostics */}
      {(data.trade_readiness || data.epv_model || data.monte_carlo) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {data.trade_readiness && <ReadinessGateChecklist readiness={data.trade_readiness} />}

          <div className="bg-[#111827] border border-slate-800 rounded-xl p-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-white">Independent Diagnostics &amp; Model Assumptions</span>
              {data.valuation_confidence && (
                <span className={`px-2 py-0.5 rounded font-mono text-[10px] border ${
                  data.valuation_confidence === 'HIGH'
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                    : data.valuation_confidence === 'LOW'
                      ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                      : 'bg-sky-500/15 text-sky-300 border-sky-500/30'
                }`}>
                  Confidence: {data.valuation_confidence}
                </span>
              )}
            </div>
            <div className="grid grid-cols-2 gap-2.5 font-mono text-[11px]">
              <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-2.5">
                <div className="text-slate-400">EPV (No-Growth Floor)</div>
                <div className="text-white font-semibold mt-0.5">{fmtPKR(data.epv_model?.intrinsic_value_pkr, 2, 'N/A')}</div>
              </div>
              <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-2.5">
                <div className="text-slate-400">Reverse DCF Implied 5Y g</div>
                <div className="text-white font-semibold mt-0.5">
                  {data.reverse_dcf_implied_growth !== null && data.reverse_dcf_implied_growth !== undefined
                    ? `${(data.reverse_dcf_implied_growth * 100).toFixed(1)}%`
                    : 'N/A'}
                </div>
              </div>
              <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-2.5">
                <div className="text-slate-400">Monte Carlo P10 / P50 / P90</div>
                <div className="text-white font-semibold mt-0.5">
                  {data.monte_carlo
                    ? `${fmtNum(data.monte_carlo.p10, 0)} / ${fmtNum(data.monte_carlo.p50, 0)} / ${fmtNum(data.monte_carlo.p90, 0)}`
                    : 'N/A'}
                </div>
              </div>
              <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-2.5">
                <div className="text-slate-400">Blume / Bottom-Up Beta</div>
                <div className="text-white font-semibold mt-0.5">
                  {vp.beta_adjusted != null ? Number(vp.beta_adjusted).toFixed(2) : 'N/A'} /{' '}
                  {data.beta_bottom_up !== null && data.beta_bottom_up !== undefined ? data.beta_bottom_up.toFixed(2) : 'N/A'}
                </div>
              </div>
            </div>

            {/* Transparent Cost-of-Capital, Tax & Cyclical Fade Assumptions */}
            {!isBlocked && (
              <div className="bg-slate-900/60 border border-slate-800 rounded-lg p-2.5 font-mono text-[10px] text-slate-300 space-y-1">
                <div className="flex flex-wrap justify-between gap-2">
                  <span>Rf: {fmtPct(vp.risk_free_rate, 2)} | ERP: {fmtPct(vp.erp, 2)} | CRP: {fmtPct(vp.crp, 2)}</span>
                  <span>g_term: {fmtPct(data.terminal_growth_rate, 2)}</span>
                </div>
                <div className="flex flex-wrap justify-between gap-2">
                  <span>
                    ICAP Eff. Tax: {fmtPct(vp.effective_tax_rate, 1)}
                    {taxMeta?.normalized_from_multiyear_median ? ' (3-5Y Median Guard)' : ''}
                  </span>
                  <span>
                    Kd: {vp.kd != null ? fmtPct(vp.kd, 2) : 'N/A'}
                    {vp.wacc_sovereign_floor_applied ? ' | WACC Sovereign Floor Active' : ''}
                  </span>
                </div>
                {cycNorm && (
                  <div className="text-sky-300">
                    8Y Cyclical Margin Fade ({cycNorm.years_count}y): EBIT {fmtPct(cycNorm.current_ebit_margin, 1)} &rarr; {fmtPct(cycNorm.median_ebit_margin, 1)} median | CapEx/Rev {fmtPct(cycNorm.median_capex_ratio, 1)}
                  </div>
                )}
                {macroProv && (
                  <div className="text-slate-400 pt-1 border-t border-slate-800/80">
                    Rf Provenance: SBP 10Y PIB {fmtPct(macroProv.risk_free_rate, 2)} (obs {macroProv.observation_date || 'N/A'}, eff {macroProv.effective_date || 'N/A'}) | Policy {fmtPct(macroProv.sbp_policy_rate, 2)}
                    {macroProv.wacc_sovereign_floor != null && (
                      <span>
                        {' '}| Floor {fmtPct(macroProv.wacc_sovereign_floor, 2)}
                        {macroProv.wacc_sovereign_floor_applied && macroProv.raw_wacc_pre_floor != null
                          ? ` (raw ${fmtPct(macroProv.raw_wacc_pre_floor, 2)} lifted)`
                          : ''}
                      </span>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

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

// --- PeerComparisonPage.tsx ---

const PRESET_GROUPS = [
  { label: 'Cement Peers', tickers: ['LUCK', 'DGKC', 'FCCL', 'MLCF'] },
  { label: 'Oil & Gas E&P', tickers: ['OGDC', 'PPL', 'MARI'] },
  { label: 'Fertilizers', tickers: ['FFC', 'EFERT', 'ENGROH'] },
  { label: 'Auto Assemblers', tickers: ['SAZEW', 'HCAR', 'GAL', 'GHNI'] },
];

export function PeerComparisonPage() {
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
    { key: 'base_period', label: 'Period / Basis', fmt: (c: any) => `${c.base_period || `FY${c.latest_fiscal_year ?? '?'}`} (${(c.basis || 'N/A').slice(0, 4)})` },
    { key: 'price_pkr', label: 'Market Price (PKR)', fmt: (c: any) => fmtNum(c.price_pkr) },
    { key: 'market_cap_pkr', label: 'Market Cap', fmt: (c: any) => fmtPKRCompact(c.market_cap_pkr) },
    { key: 'psx_pe_ttm', label: 'PSX P/E (TTM)', fmt: (c: any) => (c.psx_pe_ttm ? `${fmtNum(c.psx_pe_ttm)}x` : 'N/A') },
    { key: 'base_intrinsic_pkr', label: 'Base Fair Value (PKR)', fmt: (c: any) => fmtPKR(c.fair_value ?? c.base_intrinsic_pkr) },
    { key: 'margin_of_safety', label: 'Margin of Safety', fmt: (c: any) => (c.margin_of_safety !== null && c.margin_of_safety !== undefined ? fmtPct(c.margin_of_safety) : '—') },
    { key: 'composite_score', label: 'Quant Score (0-100)', fmt: (c: any) => fmtNum(c.composite_score, 1) },
    { key: 'roe', label: 'Return on Equity', fmt: (c: any) => fmtPct(c.metrics?.roe) },
    { key: 'roa', label: 'Return on Assets', fmt: (c: any) => fmtPct(c.metrics?.roa) },
    { key: 'gross_profit_margin', label: 'Gross Margin', fmt: (c: any) => fmtPct(c.metrics?.gross_profit_margin) },
    { key: 'operating_margin', label: 'Core Operating Margin', fmt: (c: any) => fmtPct(c.metrics?.operating_margin) },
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
                  <td className="px-4 py-2.5 text-slate-300 font-medium">Decision Readiness</td>
                  {companies.map((c: any) => (
                    <td key={c.ticker} className="px-4 py-2.5 text-right">
                      <TradeReadinessBadge status={c.trade_readiness_status} compact />
                    </td>
                  ))}
                </tr>
                <tr>
                  <td className="px-4 py-2.5 text-slate-300 font-medium">Valuation Stance</td>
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

// --- SectorIntelligencePage.tsx ---

export function SectorIntelligencePage() {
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
