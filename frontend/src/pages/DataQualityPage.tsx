import { useQuery } from '@tanstack/react-query';
import { endpoints } from '../api/client';

export default function DataQualityPage() {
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
