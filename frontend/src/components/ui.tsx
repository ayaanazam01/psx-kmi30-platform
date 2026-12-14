/* Consolidated UI Shell, Provenance Drawer & Valuation Components */

import { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Activity, BarChart3, BookOpen, Building2, Calculator, Database, FileSpreadsheet, FileText, Filter, FlaskConical, GitCompare, Layers, Menu, PieChart, ShieldAlert, ShieldCheck, X, FileCheck2, Hash, AlertTriangle, CheckCircle2, Info } from 'lucide-react';
import { endpoints, ProvenanceCell, fmtPKRCompact, fmtNum, classificationBadge, fmtPKR, fmtPct, fmtUpsidePct, tradeReadinessBadge, tradeReadinessLabel, type ModelBreakdownItem, type ValuationResponse, type ValuationStatus } from '../api/client';

// --- AppLayout.tsx ---

const KMI30_DEFAULT_TICKERS = [
  'AIRLINK', 'ATRL', 'CPHL', 'DGKC', 'EFERT', 'ENGROH', 'FCCL', 'FFC', 'FFL', 'GAL',
  'GHNI', 'HCAR', 'HUBC', 'LUCK', 'MARI', 'MEBL', 'MLCF', 'NML', 'NRL', 'OGDC',
  'PAEL', 'PPL', 'PRL', 'PSO', 'SAZEW', 'SEARL', 'SNGP', 'SSGC', 'SYS', 'TREET',
];

interface AppLayoutProps {
  children: React.ReactNode;
  selectedTicker: string;
  onSelectTicker: (ticker: string) => void;
}

export function AppLayout({ children, selectedTicker, onSelectTicker }: AppLayoutProps) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [mlModalOpen, setMlModalOpen] = useState(false);
  const navigate = useNavigate();

  const { data: health, isError: healthError, isLoading: healthLoading } = useQuery({
    queryKey: ['health'],
    queryFn: endpoints.health,
    refetchInterval: 60000,
    retry: 1,
  });

  const { data: universeData } = useQuery({
    queryKey: ['universe'],
    queryFn: endpoints.universe,
  });

  const { data: mlData } = useQuery({
    queryKey: ['mlExperiments'],
    queryFn: endpoints.mlExperiments,
    staleTime: 300000,
    retry: 1,
  });

  const mlVerified = Boolean(mlData?.any_model_beats_baseline);
  const mlPromoStatus: string = mlData?.ml_promotion_status || (mlVerified ? 'VALIDATED' : 'DISABLED');

  const tickers: string[] =
    universeData?.constituents?.map((c: { ticker: string }) => c.ticker) ?? KMI30_DEFAULT_TICKERS;

  const navItems = [
    { to: '/', label: 'Market & Index', icon: BarChart3 },
    { to: '/universe', label: 'KMI-30 Universe', icon: Layers },
    { to: `/company/${selectedTicker}`, label: 'Company Overview', icon: Building2 },
    { to: `/financials/${selectedTicker}`, label: 'Financial Statements', icon: FileSpreadsheet },
    { to: `/ratios/${selectedTicker}`, label: 'Ratios & Shariah', icon: ShieldCheck },
    { to: `/forensics/${selectedTicker}`, label: 'Forensic Quality', icon: ShieldAlert },
    { to: `/valuation/${selectedTicker}`, label: 'Valuation Models', icon: Calculator },
    { to: '/compare', label: 'Peer Comparison', icon: GitCompare },
    { to: '/sectors', label: 'Sector Intelligence', icon: PieChart },
    { to: '/screener', label: 'Quant Screener', icon: Filter },
    { to: '/ml-lab', label: 'ML Research Lab', icon: FlaskConical },
    { to: `/reports/${selectedTicker}`, label: 'Research Reports', icon: FileText },
    { to: '/data-quality', label: 'Data & OCR Audit', icon: Activity },
    { to: '/methodology', label: 'Methodology & Limits', icon: BookOpen },
  ];

  const handleTickerChange = (t: string) => {
    onSelectTicker(t);
    const path = window.location.pathname;
    if (
      path.startsWith('/company/') ||
      path.startsWith('/financials/') ||
      path.startsWith('/ratios/') ||
      path.startsWith('/forensics/') ||
      path.startsWith('/valuation/') ||
      path.startsWith('/reports/')
    ) {
      const section = path.split('/')[1];
      navigate(`/${section}/${t}`);
    }
  };

  return (
    <div className="min-h-screen bg-[#090d16] text-slate-100 flex">
      {/* Sidebar Navigation */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 bg-[#0d1320] border-r border-slate-800/90 flex flex-col transform transition-transform duration-200 lg:static lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="p-4 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 font-bold text-xs font-mono">
              KMI
            </div>
            <div>
              <div className="text-sm font-bold text-white leading-tight">PSX KMI-30</div>
              <div className="text-[10px] text-slate-400 font-mono">RESEARCH PLATFORM</div>
            </div>
          </div>
          <button onClick={() => setSidebarOpen(false)} className="lg:hidden text-slate-400">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Global Ticker Selector */}
        <div className="p-3 border-b border-slate-800/80">
          <label className="block text-[10px] uppercase tracking-wider text-slate-400 mb-1.5 font-mono">
            Active Constituent ({tickers.length})
          </label>
          <select
            value={selectedTicker}
            onChange={(e) => handleTickerChange(e.target.value)}
            aria-label="Active KMI-30 Ticker"
            className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-2 text-xs font-mono text-white focus:outline-none focus:border-emerald-500"
          >
            {tickers.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </div>

        <nav className="flex-1 overflow-y-auto p-2.5 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                onClick={() => setSidebarOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-colors ${
                    isActive
                      ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                      : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-200 border border-transparent'
                  }`
                }
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="p-3 border-t border-slate-800 text-[11px] font-mono text-slate-400 space-y-1">
          <div className="flex items-center justify-between">
            <span>API Status</span>
            <span
              className={
                healthError
                  ? 'text-rose-400'
                  : health?.status === 'online'
                    ? 'text-emerald-400'
                    : 'text-amber-400'
              }
            >
              {healthLoading ? 'checking' : healthError ? 'offline' : health?.status ?? 'unknown'}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1">
              <Database className="w-3 h-3" />{' '}
              {health?.db_backend === 'postgresql'
                ? `PostgreSQL${health?.db_server_version ? ` ${health.db_server_version}` : ''}`
                : health?.db_backend === 'unconfigured'
                  ? 'DB Unconfigured'
                  : `SQLite (${health?.journal_mode?.toUpperCase() ?? 'DB'})`}
            </span>
            <span
              className={
                healthError || health?.database !== 'healthy'
                  ? 'text-rose-400'
                  : 'text-slate-300'
              }
            >
              {healthError ? 'unreachable' : health?.database ?? '...'}
            </span>
          </div>
          <div className="flex items-center justify-between text-[10px] text-slate-500">
            <span>DB Integrity</span>
            <span className={health?.db_integrity === 'ok' ? 'text-emerald-400' : 'text-rose-400'}>
              {healthError ? 'error' : health?.db_integrity ?? 'checking'}
            </span>
          </div>
          {health?.db_sha256 && (
            <div className="flex items-center justify-between text-[10px] text-slate-500" title={`Active DB SHA-256: ${health.db_sha256}`}>
              <span>DB Hash</span>
              <span className="text-slate-400">{String(health.db_sha256).slice(0, 10)}</span>
            </div>
          )}
          {health?.statements_verified != null && (
            <div className="flex items-center justify-between text-[10px] text-slate-500">
              <span>Verified Stmts</span>
              <span className="text-emerald-400">{health.statements_verified}/{health.statements_total}</span>
            </div>
          )}
          {health?.newest_price_date && (
            <div className="flex items-center justify-between text-[10px] text-slate-500">
              <span>Prices As-Of</span>
              <span className={health?.data_freshness?.stale_warning ? 'text-amber-300' : 'text-slate-300'}>
                {health.newest_price_date}
                {health?.data_freshness?.price_lag_calendar_days != null
                  ? ` (${health.data_freshness.price_lag_calendar_days}d)`
                  : ''}
              </span>
            </div>
          )}
          {health?.data_freshness?.last_run_status && (
            <div
              className="flex items-center justify-between text-[10px] text-slate-500"
              title={`Last successful sync: ${health?.data_freshness?.last_successful_sync_utc ?? 'Never'}`}
            >
              <span>Sync Status</span>
              <span
                className={
                  health?.data_freshness?.last_run_failed || health?.database !== 'healthy'
                    ? 'text-rose-400'
                    : health?.data_freshness?.last_run_status === 'SUCCESS'
                      ? 'text-emerald-400'
                      : 'text-amber-300'
                }
              >
                {health?.database !== 'healthy' ? 'DB ERROR' : health.data_freshness.last_run_status}
              </span>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 border-b border-slate-800 bg-[#0d1320]/90 backdrop-blur px-4 lg:px-6 flex items-center justify-between sticky top-0 z-30">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setSidebarOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden p-1.5 rounded-lg bg-slate-800 text-slate-300"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="text-xs font-mono text-slate-300">
              PSX KMI-30 Clean-Room Equity Valuation &amp; Fundamental Intelligence
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-mono px-2 py-1 rounded bg-emerald-500/10 text-emerald-300 border border-emerald-500/20">
              {selectedTicker}
            </span>
            <button
              type="button"
              onClick={() => setMlModalOpen(true)}
              title="Click for ML promotion gate criteria, HAC t-stat, Deflated Sharpe, and survivorship disclosure"
              className={`hidden sm:inline-flex items-center gap-1.5 text-[11px] font-mono px-2.5 py-1 rounded border cursor-pointer transition-colors ${
                mlPromoStatus === 'VALIDATED'
                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30 hover:bg-emerald-500/20'
                  : mlPromoStatus === 'EXPLORATORY'
                    ? 'bg-amber-500/10 text-amber-300 border-amber-500/30 hover:bg-amber-500/20'
                    : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
              }`}
            >
              <Info className="w-3 h-3" />
              ML: {mlPromoStatus}
            </button>
          </div>
        </header>

        {mlModalOpen && (
          <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4" onClick={() => setMlModalOpen(false)}>
            <div className="bg-[#0f172a] border border-slate-700 rounded-xl max-w-lg w-full p-5 space-y-3 text-xs" onClick={(e) => e.stopPropagation()}>
              <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                <span className="font-mono font-bold text-white">ML Promotion Gate Status: {mlPromoStatus}</span>
                <button onClick={() => setMlModalOpen(false)} className="text-slate-400 hover:text-white"><X className="w-4 h-4" /></button>
              </div>
              <p className="text-slate-300 leading-relaxed">
                ML models run strictly as a secondary exploratory view and <strong>never</strong> override deterministic accounting valuations unless they pass every promotion gate: positive OOS Spearman IC with Newey-West HAC t-stat &gt; 2.0, Deflated Sharpe Ratio &ge; 0.95, sub-period IC stability, and net-of-cost Sharpe above all baselines (37.5 bps PSX round-trip cost).
              </p>
              {mlData?.experiments?.length > 0 && (
                <div className="bg-slate-900/90 border border-slate-800 rounded-lg p-3 space-y-1 font-mono text-[11px]">
                  {mlData.experiments.map((m: any) => (
                    <div key={m.model_name} className="flex justify-between text-slate-300">
                      <span>{m.model_name}</span>
                      <span>IC={m.mean_spearman_ic ?? 'N/A'} | HAC t={m.hac_t_stat ?? 'N/A'} | Sharpe={m.oos_sharpe_net ?? 'N/A'} ({m.promotion_status})</span>
                    </div>
                  ))}
                </div>
              )}
              <p className="text-[11px] text-amber-300/90 bg-amber-500/10 border border-amber-500/20 rounded-lg p-2.5">
                <strong>Survivorship Caveat:</strong> {mlData?.survivorship_caveat || 'Backtests cover the 30 current KMI-30 constituents and carry survivorship bias. Decision support only.'}
              </p>
            </div>
          </div>
        )}

        <div className="bg-slate-900/80 border-b border-slate-800/80 px-4 lg:px-6 py-1.5 text-[10px] font-mono text-slate-400 flex flex-wrap items-center justify-between gap-2">
          <span>DECISION-SUPPORT RESEARCH TERMINAL ONLY &mdash; NOT INVESTMENT ADVICE; NO GUARANTEED RETURNS.</span>
          {health?.newest_price_date && (
            <span>Prices As-Of: {health.newest_price_date} | Latest Filing: {health.newest_filing_date || 'N/A'}</span>
          )}
        </div>

        <main className="flex-1 p-4 lg:p-6 max-w-[1440px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}

// --- ProvenanceDrawer.tsx ---

interface ProvenanceDrawerProps {
  open: boolean;
  onClose: () => void;
  ticker: string;
  fiscalYear?: string;
  conceptCode?: string;
  cell?: ProvenanceCell | null;
}

export function ProvenanceDrawer({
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
            <div className="flex items-center justify-between gap-2">
              <div className="text-xs text-slate-400">Canonical Concept</div>
              {cell.value_origin && (
                <span
                  className={`px-2 py-0.5 text-[10px] font-mono rounded-full border ${
                    cell.value_origin === 'REPORTED'
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                      : cell.value_origin === 'DERIVED'
                      ? 'bg-sky-500/15 text-sky-300 border-sky-500/30'
                      : cell.value_origin === 'REPAIRED'
                      ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                      : 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                  }`}
                >
                  {cell.value_origin}
                </span>
              )}
            </div>
            <div className="font-mono text-emerald-300 font-semibold mt-1">{conceptCode}</div>
            <div className="text-xs text-slate-400 mt-3">Verbatim Source Label</div>
            <div className="text-white font-medium mt-1">{cell.raw_label}</div>
            {cell.raw_value_text && (
              <>
                <div className="text-xs text-slate-400 mt-3">Verbatim PDF Token</div>
                <div className="font-mono text-xs text-slate-200 mt-1">{cell.raw_value_text}</div>
              </>
            )}
            {cell.verification_evidence && (
              <>
                <div className="text-xs text-slate-400 mt-3">Verification / Derivation Evidence</div>
                <div className="font-mono text-[11px] text-slate-300 break-words mt-1">
                  {cell.verification_evidence}
                </div>
              </>
            )}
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

// --- ValuationComponents.tsx ---

interface QualityStatusBadgeProps {
  status?: ValuationStatus | string | null;
  fiscalYearUsed?: number | null;
  warning?: string | null;
  compact?: boolean;
}

export function QualityStatusBadge({
  status,
  fiscalYearUsed,
  warning,
  compact = false,
}: QualityStatusBadgeProps) {
  if (status === 'VERIFIED') {
    return (
      <span
        className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-medium rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
        title={fiscalYearUsed ? `Verified primary financial statements for FY${fiscalYearUsed}` : 'Verified Data'}
      >
        <CheckCircle2 className="w-3 h-3 shrink-0" />
        <span>Verified Data</span>
      </span>
    );
  }

  if (status === 'STALE_PERIOD_FALLBACK') {
    const tip = `Using last verified FY${fiscalYearUsed ?? '?'} statements (${warning || 'STALE_PERIOD_FALLBACK'}); newer filings blocked by accounting gate.`;
    return (
      <span
        className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-medium rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30"
        title={tip}
      >
        <AlertTriangle className="w-3 h-3 shrink-0" />
        <span>
          Stale Period Fallback{!compact && fiscalYearUsed ? ` (FY${fiscalYearUsed})` : ''}
        </span>
      </span>
    );
  }

  return (
    <span
      className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-medium rounded-full bg-rose-500/15 text-rose-300 border border-rose-500/30"
      title="Fair value withheld because underlying statements failed automated accounting validation."
    >
      <ShieldAlert className="w-3 h-3 shrink-0" />
      <span>Insufficient Verified Data</span>
    </span>
  );
}

export function TradeReadinessBadge({
  status,
  reasons,
  compact = false,
}: {
  status?: string | null;
  reasons?: string[];
  compact?: boolean;
}) {
  const tip =
    status === 'TRADE_READY'
      ? 'Passed all 6 Decision-Readiness gates (verified filings, accounting closure, fresh price, >=2 converged models, PSX liquidity, Shariah screened). Not a buy recommendation — check Valuation Stance separately.'
      : reasons && reasons.length > 0
        ? `Research Only — Failed gates: ${reasons.join(' | ')}`
        : 'Decision-readiness status computed from objective data, model, and liquidity gates.';
  return (
    <span
      title={tip}
      className={`inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono rounded border ${tradeReadinessBadge(status)}`}
    >
      {status === 'TRADE_READY' ? (
        <CheckCircle2 className="w-3 h-3 shrink-0" />
      ) : (
        <AlertTriangle className="w-3 h-3 shrink-0" />
      )}
      <span>{compact ? tradeReadinessLabel(status) : `${tradeReadinessLabel(status)}${status === 'TRADE_READY' ? ' (Data/Liq)' : ''}`}</span>
    </span>
  );
}

const GATE_LABELS: Record<string, string> = {
  verified_fresh_filings: 'Verified Fresh Annual Filings',
  accounting_gates_passed: 'BS/PL/CF Accounting & Scale Closure',
  price_fresh: 'Fresh Exchange Price (<=5d)',
  valuation_models_converged: '>=2 Independent Models Converged',
  liquidity_passed: 'PSX Liquidity (ADV >=25M & FF >=10%)',
  shariah_determinable: 'KMI-30 Shariah Screen Determinable',
};

export function ReadinessGateChecklist({
  readiness,
}: {
  readiness: NonNullable<ValuationResponse['trade_readiness']>;
}) {
  return (
    <div className="bg-[#111827] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <div>
          <span className="font-semibold text-white">Rule-Computed Decision-Readiness Gate</span>
          <p className="text-[10px] text-slate-400 mt-0.5">
            Verifies data integrity, model convergence &amp; PSX liquidity &mdash; distinct from Valuation Stance (not a Buy signal).
          </p>
        </div>
        <TradeReadinessBadge status={readiness.status} reasons={readiness.reasons} />
      </div>

      {/* Explicit 6-Gate Pass/Fail Matrix */}
      {readiness.checks && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 font-mono text-[11px]">
          {Object.entries(readiness.checks).map(([key, passed]) => (
            <div
              key={key}
              className={`flex items-center justify-between px-2.5 py-1.5 rounded border ${
                passed
                  ? 'bg-emerald-500/5 border-emerald-500/20 text-emerald-200'
                  : 'bg-rose-500/10 border-rose-500/25 text-rose-200'
              }`}
            >
              <span className="truncate pr-2">{GATE_LABELS[key] || key}</span>
              <span className="font-bold shrink-0">{passed ? 'PASS' : 'FAIL'}</span>
            </div>
          ))}
        </div>
      )}

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 font-mono text-[11px] text-slate-300 bg-slate-900/70 border border-slate-800 rounded-lg p-2.5">
        <div>
          <div className="text-[10px] text-slate-500">60d ADV</div>
          <div className="text-white font-semibold">{fmtPKRCompact(readiness.adv_60d_pkr)}</div>
        </div>
        <div>
          <div className="text-[10px] text-slate-500">Liq 5M @10%</div>
          <div className="text-white font-semibold">{readiness.days_to_liquidate_5m_at_10pct_adv ?? 'N/A'} d</div>
        </div>
        <div>
          <div className="text-[10px] text-slate-500">1Y Vol</div>
          <div className="text-white font-semibold">{fmtPct(readiness.annualized_volatility)}</div>
        </div>
        <div>
          <div className="text-[10px] text-slate-500">95% CVaR / DD</div>
          <div className="text-rose-300 font-semibold">
            {fmtPct(readiness.cvar_95_daily, 2)} / {fmtPct(readiness.max_drawdown_1y, 1)}
          </div>
        </div>
      </div>

      {readiness.reasons.length > 0 && (
        <ul className="list-disc pl-4 text-[11px] text-amber-300/90 space-y-0.5">
          {readiness.reasons.map((rsn, i) => (
            <li key={i}>{rsn}</li>
          ))}
        </ul>
      )}

      {readiness.risk_flags.length > 0 && (
        <div className="flex flex-wrap gap-1.5 pt-0.5">
          {readiness.risk_flags.map((fl) => (
            <span
              key={fl}
              className={`px-2 py-0.5 rounded font-mono text-[10px] border ${
                fl === 'OVERVALUED_VS_BASE_FV' || fl === 'SHARIAH_PROXY_SCREEN_FLAGGED' || fl === 'ALTMAN_DISTRESS_ZONE'
                  ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                  : fl === 'ELEVATED_SLOAN_ACCRUALS' || fl === 'ELEVATED_ACCRUAL_RISK'
                    ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                    : 'bg-slate-800 text-slate-300 border-slate-700'
              }`}
            >
              {fl}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

interface ValuationHeaderCardProps {
  data: ValuationResponse;
}

export function ValuationHeaderCard({ data }: ValuationHeaderCardProps) {
  const isBlocked = data.valuation_status === 'INSUFFICIENT_VERIFIED_DATA' || data.fair_value === null;
  const cd = data.circular_debt_detail;
  const hcPerShare = data.circular_debt_haircut_per_share;
  const showCircularDebt = hcPerShare !== null && hcPerShare > 0;
  const divDetails = data.divergence_details;

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-xl font-bold text-white">
              Sector-Specific Equity Valuation &mdash; {data.name || data.ticker} ({data.ticker})
            </h1>
            <QualityStatusBadge
              status={data.valuation_status}
              fiscalYearUsed={data.fiscal_year_used}
              warning={data.valuation_data_warning}
            />
            {data.trade_readiness && (
              <TradeReadinessBadge
                status={data.trade_readiness.status}
                reasons={data.trade_readiness.reasons}
              />
            )}
            <span
              title="Valuation Stance based on Margin of Safety and inter-model convergence"
              className={`px-2 py-0.5 text-xs rounded border ${classificationBadge(data.classification)}`}
            >
              Stance: {data.classification}
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1 font-mono">
            Sector: {data.sector_name || data.sector_code || 'N/A'}
            {data.base_period
              ? ` | Base: ${data.base_period} (${data.basis || 'VERIFIED'})`
              : data.fiscal_year_used
                ? ` | FY${data.fiscal_year_used} (${data.basis || 'VERIFIED'})`
                : ''}
            {!isBlocked && (
              <>
                {' '}
                | Ke: {fmtPct(data.cost_of_equity)} | WACC:{' '}
                {data.wacc !== null && data.wacc !== undefined ? fmtPct(data.wacc) : 'N/A (Bank - Ke only)'}
              </>
            )}
          </p>
        </div>
      </div>

      {/* Stale-Period Fallback Note */}
      {data.valuation_status === 'STALE_PERIOD_FALLBACK' && (
        <div className="bg-amber-500/10 border border-amber-500/30 rounded-xl p-3.5 flex items-start gap-2.5 text-xs text-amber-200">
          <Info className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">Stale Period Fallback ({data.valuation_data_warning}):</span> Valuation
            uses verified <span className="font-mono">FY{data.fiscal_year_used}</span> statements because newer filings
            (up to <span className="font-mono">FY{data.latest_filing_fiscal_year ?? '?'}</span>) were blocked by
            accounting identity or reporting-scale checks.
          </div>
        </div>
      )}

      {/* Blocked-Ticker Protection */}
      {isBlocked ? (
        <div className="bg-rose-500/10 border border-rose-500/30 rounded-xl p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div className="flex items-start gap-3">
            <ShieldAlert className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
            <div className="text-xs text-rose-100 space-y-1">
              <div className="font-semibold text-sm text-rose-200">
                Fair Value &amp; Upside Withheld &mdash; Insufficient Verified Data
              </div>
              <p className="text-rose-200/80 leading-relaxed">
                Underlying financial statements for {data.ticker} failed automated accounting validation (
                <span className="font-mono">{data.statement_validation_status}</span>
                {data.latest_filing_fiscal_year ? ` through FY${data.latest_filing_fiscal_year}` : ''}). To prevent
                silent valuation errors, intrinsic value and upside are withheld rather than interpolated.
              </p>
            </div>
          </div>
          <div className="bg-[#111827] border border-slate-800 rounded-lg px-4 py-3 shrink-0 text-right">
            <div className="text-[11px] font-mono text-slate-400">MARKET PRICE</div>
            <div className="text-xl font-bold font-mono text-white mt-0.5">
              {data.current_price !== null ? fmtPKR(data.current_price) : 'N/A'}
            </div>
            <div className="text-[11px] font-mono text-rose-300 mt-0.5">Fair Value: Withheld</div>
          </div>
        </div>
      ) : (
        <>
          {/* Bear / Base / Bull + Market Price Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
            {(['BEAR', 'BASE', 'BULL'] as const).map((sc) => {
              const item = data.scenarios?.[sc];
              const upsidePos = (item?.upside_pct ?? 0) >= 0;
              return (
                <div key={sc} className="bg-[#111827] border border-slate-800 rounded-xl p-4">
                  <div className="text-xs font-mono text-slate-400">{sc} CASE FAIR VALUE</div>
                  <div className="text-2xl font-bold font-mono text-white mt-1">
                    {fmtPKR(item?.fair_value)}
                  </div>
                  <div className={`text-[11px] font-mono mt-1 ${upsidePos ? 'text-emerald-300' : 'text-rose-300'}`}>
                    Upside: {fmtUpsidePct(item?.upside_pct)} | MoS: {fmtPct(item?.margin_of_safety)}
                  </div>
                </div>
              );
            })}
            <div className="bg-[#111827] border border-emerald-500/30 rounded-xl p-4">
              <div className="text-xs font-mono text-emerald-400">MARKET PRICE</div>
              <div className="text-2xl font-bold font-mono text-white mt-1">
                {fmtPKR(data.current_price)}
              </div>
              <div className="text-[11px] text-slate-400 mt-1 font-mono">
                Data Quality Score: {fmtPct(data.data_quality_score, 0)}
              </div>
            </div>
          </div>

          {/* Circular-Debt Haircut Callout */}
          {showCircularDebt && (
            <div className="bg-sky-500/10 border border-sky-500/30 rounded-xl p-3.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs">
              <div className="text-sky-100">
                <span className="font-semibold text-sky-300">Circular-Debt Receivables Haircut:</span>{' '}
                <span className="font-mono font-bold text-white">-PKR {fmtNum(hcPerShare)} / share</span>
                {cd?.dso_days !== null && cd?.dso_days !== undefined && (
                  <span className="font-mono text-sky-200 ml-2">
                    (DSO: {fmtNum(cd.dso_days, 1)}d vs {fmtNum(cd.dso_benchmark_days, 0)}d benchmark
                    {cd.haircut_rate !== null && cd.haircut_rate !== undefined
                      ? `, ${fmtPct(cd.haircut_rate, 0)} excess haircut`
                      : ''}
                    )
                  </span>
                )}
              </div>
              <div className="text-[11px] font-mono text-sky-300/90">
                {cd?.applied_to_composite
                  ? `Unadjusted Composite: ${fmtPKR(data.unadjusted_fair_value)} -> Adjusted: ${fmtPKR(data.fair_value)}`
                  : 'DCF-level exposure reported (DCF_FCFF excluded from composite blend)'}
              </div>
            </div>
          )}

          {/* Inter-Model Divergence Banner */}
          {data.valuation_divergence_warning && divDetails && (
            <div className="bg-amber-500/10 border border-amber-500/30 rounded-xl p-3.5 flex items-start gap-2.5 text-xs text-amber-100">
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <div>
                  <span className="font-semibold text-amber-300">Inter-Model Divergence Warning:</span> Active models
                  diverge by <span className="font-mono font-bold">{(divDetails.spread_ratio * 100).toFixed(0)}%</span> (
                  <span className="font-mono">{divDetails.max_min_ratio.toFixed(2)}x</span> high/low ratio):{' '}
                  <span className="font-mono">{divDetails.high_model}</span> at{' '}
                  <span className="font-mono">PKR {fmtNum(divDetails.high_value)}</span> vs{' '}
                  <span className="font-mono">{divDetails.low_model}</span> at{' '}
                  <span className="font-mono">PKR {fmtNum(divDetails.low_value)}</span>.
                </div>
                {divDetails.explanation && (
                  <div className="text-[11px] text-amber-200/90 leading-relaxed">
                    <span className="font-mono text-amber-300/90">[{divDetails.category || 'ROOT_CAUSE'}]</span>{' '}
                    {divDetails.explanation}
                  </div>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

interface ModelBreakdownCardsProps {
  models: ModelBreakdownItem[];
}

const EXCLUSION_LABELS: Record<string, string> = {
  DISABLED_FOR_SECTOR: 'Disabled for Sector',
  NON_MEANINGFUL_DIVIDEND: 'Non-Meaningful Dividend',
  UNSUITABLE_LOW_PAYOUT_REINVESTOR: 'Low-Payout Reinvestor (<30% Payout)',
  NON_POSITIVE_OR_MISSING_FCFF: 'Non-Positive FCFF',
  NON_POSITIVE_TERMINAL_FCFF: 'Non-Positive Terminal FCFF',
  NON_POSITIVE_EQUITY_VALUE: 'Non-Positive Equity Value',
  DA_SCALE_ANOMALY: 'D&A Scale Anomaly',
};

export function ModelBreakdownCards({ models }: ModelBreakdownCardsProps) {
  if (!models || models.length === 0) {
    return (
      <div className="bg-[#111827] border border-slate-800 rounded-xl p-5 text-xs text-slate-400">
        No component valuation models were executed because verified accounting statements are unavailable.
      </div>
    );
  }

  return (
    <div className="bg-[#111827] border border-slate-800 rounded-xl p-5">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-white">Component Model Breakdown (Base Scenario)</h2>
        <span className="text-[11px] font-mono text-slate-400">
          Weights re-normalized dynamically across active models to 100.0%
        </span>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {models.map((m) => {
          const isValid = m.status === 'VALID' && m.adjusted_value !== null;
          const reasonText =
            (m.exclusion_reason && EXCLUSION_LABELS[m.exclusion_reason]) ||
            m.exclusion_reason ||
            m.status;

          return (
            <div
              key={m.model_name}
              className={`rounded-lg p-4 border ${
                isValid
                  ? 'bg-slate-900/70 border-slate-800'
                  : 'bg-slate-900/35 border-slate-800/60 opacity-80'
              }`}
            >
              <div className="flex items-center justify-between gap-2 text-xs font-mono">
                <span className={isValid ? 'text-emerald-300 font-semibold' : 'text-slate-400 font-semibold'}>
                  {m.model_name}
                </span>
                {isValid ? (
                  <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-[11px]">
                    {(m.normalized_weight * 100).toFixed(1)}%
                  </span>
                ) : (
                  <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700 text-[10px] font-sans">
                    Excluded &middot; {reasonText}
                  </span>
                )}
              </div>

              <div className="text-xl font-bold font-mono text-white mt-2">
                {isValid ? fmtPKR(m.adjusted_value) : '—'}
              </div>

              {isValid ? (
                <div className="text-[11px] font-mono text-slate-400 mt-1 space-y-0.5">
                  <div>
                    Upside:{' '}
                    <span className={(m.upside_pct ?? 0) >= 0 ? 'text-emerald-300' : 'text-rose-300'}>
                      {fmtUpsidePct(m.upside_pct)}
                    </span>{' '}
                    | Base Wt: {(m.base_weight * 100).toFixed(0)}%
                  </div>
                  {m.circular_debt_haircut_per_share !== null && m.circular_debt_haircut_per_share > 0 && (
                    <div className="text-sky-300">
                      CD Haircut: -PKR {fmtNum(m.circular_debt_haircut_per_share)}/sh
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-[11px] text-slate-500 mt-1 space-y-1">
                  <div>Weight: 0.0% ({reasonText})</div>
                  {typeof m.details?.suitability_note === 'string' && (
                    <div className="text-[10px] text-slate-400 leading-snug">{m.details.suitability_note}</div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
