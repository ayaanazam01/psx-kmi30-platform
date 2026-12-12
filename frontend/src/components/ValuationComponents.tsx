import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import {
  classificationBadge,
  fmtNum,
  fmtPKR,
  fmtPct,
  fmtUpsidePct,
  type ModelBreakdownItem,
  type ValuationResponse,
  type ValuationStatus,
} from '../api/client';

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
          <div className="flex items-center gap-2.5 flex-wrap">
            <h1 className="text-xl font-bold text-white">
              Sector-Specific Equity Valuation &mdash; {data.name || data.ticker} ({data.ticker})
            </h1>
            <QualityStatusBadge
              status={data.valuation_status}
              fiscalYearUsed={data.fiscal_year_used}
              warning={data.valuation_data_warning}
            />
            <span className={`px-2 py-0.5 text-xs rounded border ${classificationBadge(data.classification)}`}>
              {data.classification}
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
              <div>
                <span className="font-semibold text-amber-300">Inter-Model Divergence Warning:</span> Active models
                diverge by <span className="font-mono font-bold">{(divDetails.spread_ratio * 100).toFixed(0)}%</span> (
                <span className="font-mono">{divDetails.max_min_ratio.toFixed(2)}x</span> high/low ratio):{' '}
                <span className="font-mono">{divDetails.high_model}</span> at{' '}
                <span className="font-mono">PKR {fmtNum(divDetails.high_value)}</span> vs{' '}
                <span className="font-mono">{divDetails.low_model}</span> at{' '}
                <span className="font-mono">PKR {fmtNum(divDetails.low_value)}</span>.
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
  NON_POSITIVE_OR_MISSING_FCFF: 'Non-Positive FCFF',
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
                <div className="text-[11px] text-slate-500 mt-1">
                  Weight: 0.0% ({reasonText})
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
