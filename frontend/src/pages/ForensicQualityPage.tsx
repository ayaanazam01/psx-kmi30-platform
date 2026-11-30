import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ShieldAlert, CheckCircle2, XCircle } from 'lucide-react';
import { endpoints, fmtNum } from '../api/client';

export default function ForensicQualityPage({ selectedTicker }: { selectedTicker: string }) {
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
          <div className="text-[11px] text-slate-400 mt-1">{zCell?.status_reason || 'Safe > 2.60'}</div>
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
