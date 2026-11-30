import { X, FileCheck2, Hash, FileText, Layers } from 'lucide-react';
import { ProvenanceCell, fmtPKRCompact, fmtNum } from '../api/client';

interface ProvenanceDrawerProps {
  open: boolean;
  onClose: () => void;
  ticker: string;
  fiscalYear?: string;
  conceptCode?: string;
  cell?: ProvenanceCell | null;
}

export default function ProvenanceDrawer({
  open,
  onClose,
  ticker,
  fiscalYear,
  conceptCode,
  cell,
}: ProvenanceDrawerProps) {
  if (!open || !cell) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm">
      <div className="w-full max-w-md bg-[#0e1422] border-l border-slate-800 h-full overflow-y-auto p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 pb-4 mb-5">
          <div>
            <span className="text-[11px] uppercase tracking-wider text-emerald-400 font-mono">
              Line-Item Provenance Audit
            </span>
            <h3 className="text-lg font-bold text-white mt-0.5">
              {ticker} &bull; FY{fiscalYear}
            </h3>
          </div>
          <button
            onClick={onClose}
            aria-label="Close provenance drawer"
            className="p-2 rounded-lg bg-slate-800/70 hover:bg-slate-700 text-slate-300"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="space-y-4 text-sm">
          <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-4">
            <div className="text-xs text-slate-400">Canonical Concept</div>
            <div className="font-mono text-emerald-300 font-semibold mt-1">{conceptCode}</div>
            <div className="text-xs text-slate-400 mt-3">Verbatim Source Label</div>
            <div className="text-white font-medium mt-1">{cell.raw_label}</div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-3">
              <div className="text-xs text-slate-400">Reported Value</div>
              <div className="font-mono text-white font-semibold mt-1">
                {fmtNum(cell.reported_value, 2)}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">Scale &times;{fmtNum(cell.reporting_scale, 0)}</div>
            </div>
            <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-3">
              <div className="text-xs text-slate-400">Normalized PKR</div>
              <div className="font-mono text-emerald-300 font-semibold mt-1">
                {fmtPKRCompact(cell.normalized_value_pkr)}
              </div>
              <div className="text-[11px] text-slate-500 mt-1">
                {cell.is_comparative ? 'Comparative Col' : 'Primary Current Col'}
              </div>
            </div>
          </div>

          <div className="bg-slate-900/80 border border-slate-800 rounded-lg p-4 space-y-3">
            <div className="flex items-start gap-2.5">
              <FileText className="w-4 h-4 text-sky-400 shrink-0 mt-0.5" />
              <div>
                <div className="text-xs text-slate-400">Source Official PDF</div>
                <div className="text-xs font-mono text-slate-200 break-all mt-0.5">
                  {cell.source_file_name}
                </div>
              </div>
            </div>

            <div className="flex items-start gap-2.5">
              <Layers className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <div className="text-xs text-slate-400">PDF Page &amp; Note Reference</div>
                <div className="text-xs font-mono text-slate-200 mt-0.5">
                  Page {cell.page_number ?? 'N/A'} {cell.note_ref ? `| Note ${cell.note_ref}` : ''}
                </div>
              </div>
            </div>

            <div className="flex items-start gap-2.5">
              <Hash className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
              <div>
                <div className="text-xs text-slate-400">SHA-256 Digest</div>
                <div className="text-[11px] font-mono text-slate-300 break-all mt-0.5">
                  {cell.source_doc_sha256}
                </div>
              </div>
            </div>

            {cell.bbox && (
              <div className="flex items-start gap-2.5">
                <FileCheck2 className="w-4 h-4 text-purple-400 shrink-0 mt-0.5" />
                <div>
                  <div className="text-xs text-slate-400">PDF Coordinate Bounding Box</div>
                  <div className="text-[11px] font-mono text-slate-300 mt-0.5">
                    [{cell.bbox.join(', ')}]
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
