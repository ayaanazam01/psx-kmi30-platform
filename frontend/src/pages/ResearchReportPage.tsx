import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Download, FileText } from 'lucide-react';
import { endpoints, fmtPKR, fmtPct, apiUrl } from '../api/client';

export default function ResearchReportPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();

  const { data: comp, isLoading } = useQuery({
    queryKey: ['company', ticker],
    queryFn: () => endpoints.company(ticker),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Preparing {ticker} Research Report...</div>;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <FileText className="w-5 h-5 text-emerald-400" /> Institutional Equity Research Exports &mdash; {ticker}
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Download complete tearsheets, markdown investment memos, and normalized statement CSVs
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            href={apiUrl(`/reports/${ticker}/download?format=html`)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-emerald-500 text-slate-950 font-semibold text-xs hover:bg-emerald-400"
          >
            <Download className="w-3.5 h-3.5" /> HTML Tearsheet
          </a>
          <a
            href={apiUrl(`/reports/${ticker}/download?format=md`)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 text-white text-xs hover:bg-slate-700"
          >
            <Download className="w-3.5 h-3.5" /> Markdown Memo
          </a>
          <a
            href={apiUrl(`/reports/${ticker}/download?format=csv`)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-800 text-white text-xs hover:bg-slate-700"
          >
            <Download className="w-3.5 h-3.5" /> Financials CSV
          </a>
        </div>
      </div>

      {/* Preview Panel */}
      {comp && (
        <div className="bg-[#111827] border border-slate-800 rounded-xl p-6 space-y-5">
          <div className="border-b border-slate-800 pb-4">
            <h2 className="text-lg font-bold text-white">{comp.name} ({ticker}) &mdash; Equity Research Preview</h2>
            <div className="text-xs text-slate-400 mt-1">
              Sector: {comp.sector_name} | Signal: {comp.valuation_classification} | Coverage FYs: {(comp.years_covered || []).join(', ')}
            </div>
          </div>

          <p className="text-sm text-slate-200 leading-relaxed">{comp.thesis_summary}</p>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 font-mono text-xs">
            <div className="bg-slate-900 rounded-lg p-3">
              <div className="text-slate-400">Bear Value</div>
              <div className="text-white font-bold mt-1">{fmtPKR(comp.scenarios?.bear_pkr)}</div>
            </div>
            <div className="bg-slate-900 rounded-lg p-3">
              <div className="text-slate-400">Base Value</div>
              <div className="text-emerald-400 font-bold mt-1">{fmtPKR(comp.scenarios?.base_pkr)}</div>
            </div>
            <div className="bg-slate-900 rounded-lg p-3">
              <div className="text-slate-400">Bull Value</div>
              <div className="text-white font-bold mt-1">{fmtPKR(comp.scenarios?.bull_pkr)}</div>
            </div>
            <div className="bg-slate-900 rounded-lg p-3">
              <div className="text-slate-400">Margin of Safety</div>
              <div className="text-emerald-300 font-bold mt-1">
                {comp.scenarios?.margin_of_safety !== null && comp.scenarios?.margin_of_safety !== undefined
                  ? fmtPct(comp.scenarios.margin_of_safety)
                  : '—'}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
