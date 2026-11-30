import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { FileSearch } from 'lucide-react';
import { endpoints, fmtPKRCompact, fmtNum, ProvenanceCell } from '../api/client';
import ProvenanceDrawer from '../components/ProvenanceDrawer';

export default function FinancialStatementsPage({ selectedTicker }: { selectedTicker: string }) {
  const params = useParams();
  const ticker = (params.ticker || selectedTicker).toUpperCase();
  const [basis, setBasis] = useState<string | undefined>(undefined);
  const [tab, setTab] = useState<'PL' | 'BS' | 'CF'>('PL');
  const [drawerState, setDrawerState] = useState<{
    open: boolean;
    fy?: string;
    concept?: string;
    cell?: ProvenanceCell | null;
  }>({ open: false });

  const { data, isLoading } = useQuery({
    queryKey: ['financials', ticker, basis],
    queryFn: () => endpoints.financials(ticker, basis),
  });

  if (isLoading) return <div className="p-8 text-slate-400 font-mono text-sm">Loading {ticker} Statements...</div>;

  const years: number[] = data?.years || [];
  const rows: any[] = data?.statements?.[tab] || [];
  const bases: string[] = data?.available_bases || [];

  const formatCellVal = (concept: string, val: number) => {
    if (concept === 'eps_basic' || concept === 'eps_diluted') return `${fmtNum(val, 2)} PKR`;
    return fmtPKRCompact(val);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-white">
            Normalized Financial Statements &mdash; {data?.company_name} ({ticker})
          </h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Click any financial value to inspect its SHA-256 PDF source, page number, note ref, and bounding box
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {bases.map((b) => (
            <button
              key={b}
              onClick={() => setBasis(b)}
              className={`px-3 py-1.5 rounded-lg text-xs font-mono border ${
                data?.selected_basis === b
                  ? 'bg-emerald-500/20 border-emerald-500/40 text-emerald-300'
                  : 'bg-slate-900 border-slate-700 text-slate-400'
              }`}
            >
              {b}
            </button>
          ))}
        </div>
      </div>

      {/* Statement Tabs */}
      <div className="flex gap-2 border-b border-slate-800 pb-2">
        {[
          { k: 'PL', label: 'Income Statement (PL)' },
          { k: 'BS', label: 'Balance Sheet (BS)' },
          { k: 'CF', label: 'Cash Flow Statement (CF)' },
        ].map((t) => (
          <button
            key={t.k}
            onClick={() => setTab(t.k as 'PL' | 'BS' | 'CF')}
            className={`px-4 py-2 rounded-lg text-xs font-medium ${
              tab === t.k ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Multi-Year Table */}
      <div className="bg-[#111827] border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="bg-slate-900/90 text-slate-400 border-b border-slate-800 text-left">
                <th className="px-4 py-3">Canonical Line Item</th>
                <th className="px-4 py-3">Verbatim Source Label</th>
                {years.map((y) => (
                  <th key={y} className="px-4 py-3 text-right font-mono">
                    FY{y}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={2 + years.length} className="px-4 py-8 text-center text-slate-400">
                    No {tab} statement lines available for {ticker} ({data?.selected_basis || 'N/A'}).
                  </td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr key={r.concept_code} className="hover:bg-slate-800/40">
                    <td className="px-4 py-2.5 font-mono text-emerald-300">{r.concept_code}</td>
                    <td className="px-4 py-2.5 text-slate-300">{r.raw_label}</td>
                    {years.map((y) => {
                      const cell: ProvenanceCell | undefined = r.values?.[String(y)];
                      return (
                        <td key={y} className="px-4 py-2.5 text-right font-mono">
                          {cell ? (
                            <button
                              onClick={() =>
                                setDrawerState({
                                  open: true,
                                  fy: String(y),
                                  concept: r.concept_code,
                                  cell,
                                })
                              }
                              title="Inspect PDF Provenance"
                              className="inline-flex items-center gap-1 text-white hover:text-emerald-300 underline decoration-dotted decoration-slate-600"
                            >
                              {formatCellVal(r.concept_code, cell.normalized_value_pkr)}
                              <FileSearch className="w-3 h-3 text-slate-500" />
                            </button>
                          ) : (
                            <span className="text-slate-600">N/A</span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Provenance Slide-over */}
      <ProvenanceDrawer
        open={drawerState.open}
        onClose={() => setDrawerState({ open: false })}
        ticker={ticker}
        fiscalYear={drawerState.fy}
        conceptCode={drawerState.concept}
        cell={drawerState.cell}
      />
    </div>
  );
}
