import { useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  BarChart3,
  BookOpen,
  Building2,
  Calculator,
  Database,
  FileSpreadsheet,
  FileText,
  Filter,
  FlaskConical,
  GitCompare,
  Layers,
  Menu,
  PieChart,
  ShieldAlert,
  ShieldCheck,
  X,
} from 'lucide-react';
import { endpoints } from '../api/client';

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

export default function AppLayout({ children, selectedTicker, onSelectTicker }: AppLayoutProps) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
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
              <Database className="w-3 h-3" /> SQLite ({health?.journal_mode?.toUpperCase() ?? 'DB'})
            </span>
            <span className="text-slate-300">
              {healthError ? 'unreachable' : health?.database ?? '...'}
            </span>
          </div>
          <div className="flex items-center justify-between text-[10px] text-slate-500">
            <span>DB Integrity</span>
            <span className={health?.db_integrity === 'ok' ? 'text-emerald-400' : 'text-amber-300'}>
              {healthError ? 'error' : health?.db_integrity ?? 'checking'}
            </span>
          </div>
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
            <span
              title={
                mlVerified
                  ? 'Purged walk-forward CV (45-day embargo, 35bps tx cost) verified positive OOS IC, IC-IR >= 0.30, and Net Sharpe above baselines.'
                  : 'Purged walk-forward CV (45-day embargo, 35bps tx cost) empirical honesty gate: complex ML models did not meet all baseline/IC-IR verification thresholds.'
              }
              className={`hidden sm:inline-block text-[11px] font-mono px-2 py-1 rounded border ${
                mlVerified
                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                  : 'bg-amber-500/10 text-amber-300 border-amber-500/30'
              }`}
            >
              ML Integrity: {mlVerified ? 'VERIFIED' : 'NOT VERIFIED'}
            </span>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1440px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
