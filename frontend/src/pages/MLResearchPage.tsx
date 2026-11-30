import { useQuery } from '@tanstack/react-query';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { AlertCircle, CheckCircle2, FlaskConical } from 'lucide-react';
import { endpoints, fmtNum } from '../api/client';

export default function MLResearchPage() {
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
