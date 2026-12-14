export type StatementValidationStatus = 'VERIFIED' | 'REVIEW_REQUIRED' | 'REJECTED';

export type ValuationStatus =
  | 'VERIFIED'
  | 'STALE_PERIOD_FALLBACK'
  | 'INSUFFICIENT_VERIFIED_DATA';

export type ModelStatus =
  | 'VALID'
  | 'INVALID'
  | 'DISABLED_FOR_SECTOR'
  | 'NON_MEANINGFUL_DIVIDEND';

export interface CircularDebtDetail {
  dso_days: number | null;
  dso_benchmark_days: number | null;
  excess_receivables_pkr: number | null;
  haircut_rate: number | null;
  circular_debt_haircut_per_share: number;
  applied_to_composite: boolean;
}

export interface DivergenceDetails {
  high_model: string;
  high_value: number;
  low_model: string;
  low_value: number;
  median_value: number | null;
  spread_ratio: number;
  max_min_ratio: number;
  category?: string | null;
  explanation?: string | null;
}

export interface ModelBreakdownItem {
  model_name: string;
  status: ModelStatus;
  raw_value: number | null;
  adjusted_value: number | null;
  base_weight: number;
  normalized_weight: number;
  exclusion_reason: string | null;
  circular_debt_haircut_per_share: number | null;
  upside_pct: number | null;
  details?: Record<string, unknown> | null;
}

export interface ScenarioValuationItem {
  scenario: 'BEAR' | 'BASE' | 'BULL';
  is_applicable: boolean;
  fair_value: number | null;
  current_price: number | null;
  upside_pct: number | null;
  margin_of_safety: number | null;
  classification: string;
  wacc: number | null;
  cost_of_equity: number | null;
  terminal_growth_rate: number | null;
  unadjusted_fair_value: number | null;
  circular_debt_haircut_per_share: number | null;
}

export interface SensitivityMatrixData {
  row_label?: string;
  col_label?: string;
  wacc_values: number[];
  terminal_growth_values: number[];
  matrix_pkr: (number | null)[][];
}

export interface ValuationResponse {
  ticker: string;
  name: string | null;
  sector_code: string | null;
  sector_name: string | null;
  available: boolean;

  statement_validation_status: StatementValidationStatus;
  valuation_status: ValuationStatus;

  fiscal_year_used: number | null;
  latest_filing_fiscal_year: number | null;
  basis: string | null;
  base_period?: string | null;
  has_ttm?: boolean;

  current_price: number | null;
  unadjusted_fair_value: number | null;
  circular_debt_haircut_per_share: number | null;
  fair_value: number | null;
  upside_pct: number | null;
  margin_of_safety: number | null;

  classification: string;
  valuation_data_warning: string | null;

  circular_debt_detail: CircularDebtDetail | null;
  valuation_divergence_warning: boolean;
  divergence_details: DivergenceDetails | null;

  wacc: number | null;
  cost_of_equity: number | null;
  terminal_growth_rate: number | null;
  data_quality_score: number | null;
  methodology_version: string | null;

  models: ModelBreakdownItem[];
  scenarios: Record<string, ScenarioValuationItem>;
  sensitivity: SensitivityMatrixData | null;
  parameters?: Record<string, unknown> | null;
  notes?: string | null;

  epv_model?: {
    status: string;
    reason?: string | null;
    intrinsic_value_pkr: number | null;
    nopat_pkr?: number | null;
    wacc_used?: number | null;
  } | null;
  reverse_dcf_implied_growth?: number | null;
  monte_carlo?: {
    n_draws: number;
    p10: number;
    p25: number;
    p50: number;
    p75: number;
    p90: number;
    conservative_entry_range_pkr: [number, number];
  } | null;
  beta_bottom_up?: number | null;
  valuation_confidence?: 'HIGH' | 'MODERATE' | 'LOW' | string | null;
  macro_provenance?: {
    risk_free_rate?: number;
    observation_date?: string | null;
    effective_date?: string | null;
    sbp_policy_rate?: number;
    sbp_policy_effective_date?: string | null;
    source?: string | null;
    source_url?: string | null;
    wacc_sovereign_floor?: number | null;
    wacc_sovereign_floor_spread_bps?: number;
    wacc_sovereign_floor_applied?: boolean;
    raw_wacc_pre_floor?: number | null;
    wacc_sovereign_floor_rationale?: string | null;
  } | null;
  trade_readiness?: {
    status: 'TRADE_READY' | 'RESEARCH_ONLY' | 'INSUFFICIENT_VERIFIED_DATA';
    valuation_stance?: string | null;
    investment_recommendation?: string | null;
    checks: Record<string, boolean>;
    reasons: string[];
    risk_flags: string[];
    adv_60d_pkr?: number | null;
    days_to_liquidate_5m_at_10pct_adv?: number | null;
    annualized_volatility?: number | null;
    max_drawdown_1y?: number | null;
    cvar_95_daily?: number | null;
    readiness_note?: string;
    disclaimer?: string;
  } | null;
}

export interface ScreenerRow {
  ticker: string;
  name: string;
  sector_code: string;
  sector_name: string;
  price_pkr: number | null;
  market_cap_pkr: number | null;
  psx_pe_ttm: number | null;
  statement_validation_status: StatementValidationStatus;
  valuation_status: ValuationStatus;
  base_period?: string | null;
  basis?: string | null;
  valuation_confidence?: string | null;
  trade_readiness_status?: 'TRADE_READY' | 'RESEARCH_ONLY' | 'INSUFFICIENT_VERIFIED_DATA';
  trade_readiness_checks?: Record<string, boolean>;
  trade_readiness_reasons?: string[];
  risk_flags?: string[];
  fiscal_year_used: number | null;
  fair_value: number | null;
  upside_pct: number | null;
  intrinsic_value_pkr: number | null;
  margin_of_safety: number | null;
  implied_upside: number | null;
  classification: string;
  valuation_data_warning: string | null;
  valuation_divergence_warning: boolean;
  circular_debt_haircut_per_share: number | null;
  composite_score: number | null;
  kmi30_rank: number | null;
  sector_rank: number | null;
  value_score: number | null;
  quality_score: number | null;
  growth_score: number | null;
  balance_sheet_score: number | null;
  cash_flow_score: number | null;
  dividend_score: number | null;
  momentum_score: number | null;
  low_volatility_score: number | null;
  data_completeness_score?: number | null;
  piotroski_f_score: number | null;
  shariah_compliant: boolean | null;
}

import axios from 'axios';

const defaultApiOrigin = import.meta.env.PROD ? 'https://psx-kmi30-api.vercel.app' : '';
const rawApiOrigin = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || defaultApiOrigin;
export const API_BASE_URL = `${rawApiOrigin ? rawApiOrigin.replace(/\/+$/, '') : ''}/api/v1`;

export function apiUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${normalized}`;
}

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
});

export interface ProvenanceCell {
  normalized_value_pkr: number;
  reported_value: number;
  raw_value_text?: string | null;
  reporting_scale: number;
  page_number?: number | null;
  note_ref?: string | null;
  raw_label: string;
  source_file_name: string;
  source_doc_sha256: string;
  is_comparative: boolean;
  bbox?: number[] | null;
  extraction_method?: string;
  verification_status?: string;
  value_origin?: 'REPORTED' | 'DERIVED' | 'REPAIRED' | 'UNVERIFIED' | string;
  verification_evidence?: string | null;
}

export function fmtPKRCompact(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return 'N/A';
  const abs = Math.abs(val);
  const sign = val < 0 ? '-' : '';
  if (abs >= 1e12) return `${sign}PKR ${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}PKR ${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}PKR ${(abs / 1e6).toFixed(2)}M`;
  return `${sign}PKR ${abs.toLocaleString('en-US', { maximumFractionDigits: 2 })}`;
}

export function fmtNum(val: number | null | undefined, dec = 2): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return 'N/A';
  return val.toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

export function fmtPKR(val: number | null | undefined, dec = 2, fallback = 'Withheld'): string {
  if (val === null || val === undefined || !Number.isFinite(val) || val <= 0) return fallback;
  return `PKR ${fmtNum(val, dec)}`;
}

export function fmtPct(val: number | null | undefined, dec = 1): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return 'N/A';
  return `${(val * 100).toFixed(dec)}%`;
}

export function fmtUpsidePct(val: number | null | undefined, dec = 1, fallback = '—'): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return fallback;
  const pct = val * 100;
  const sign = pct > 0 ? '+' : '';
  return `${sign}${pct.toFixed(dec)}%`;
}

/**
 * Null-last comparator for screener/universe rows: null, undefined, NaN, and blocked rows
 * ALWAYS sort to the bottom regardless of ascending or descending direction.
 */
export function sortNullLast<T>(
  rows: T[],
  getter: (row: T) => number | null | undefined,
  direction: 'asc' | 'desc' = 'desc',
): T[] {
  const valid: T[] = [];
  const nulls: T[] = [];
  for (const row of rows) {
    const v = getter(row);
    if (v === null || v === undefined || !Number.isFinite(v)) {
      nulls.push(row);
    } else {
      valid.push(row);
    }
  }
  valid.sort((a, b) => {
    const va = getter(a) as number;
    const vb = getter(b) as number;
    return direction === 'asc' ? va - vb : vb - va;
  });
  return [...valid, ...nulls];
}

const MULTIPLE_RATIO_CODES = new Set([
  'current_ratio',
  'quick_ratio',
  'cash_ratio',
  'ocf_to_current_liabilities',
  'debt_to_equity',
  'liabilities_to_equity',
  'net_debt_to_ebitda',
  'cfo_to_net_income',
]);

/**
 * Format fundamental ratios cleanly by unit and metric semantics:
 * - Multiple-style ratios (Current Ratio, Debt/Equity, CFO/NI, Net Debt/EBITDA) render as "1.85x"
 * - Percentage-style ratios (margins, ROE, ROA, growth, yield) render as "24.50%"
 * - Monetary PKR values render compactly; DAYS render as "42.1 d"; TIMES render as "8.40x"
 */
export function formatFundamentalValue(
  metricCode: string,
  unit: string,
  val: number | null | undefined,
): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return 'N/A';
  if (unit === 'PKR') return fmtPKRCompact(val);
  if (unit === 'PKR_PER_SHARE') return `PKR ${fmtNum(val, 2)}`;
  if (unit === 'DAYS') return `${fmtNum(val, 1)} d`;
  if (unit === 'TIMES' || MULTIPLE_RATIO_CODES.has(metricCode)) return `${fmtNum(val, 2)}x`;
  if (unit === 'RATIO' || unit === 'PCT') return `${(val * 100).toFixed(2)}%`;
  return fmtNum(val, 2);
}

export function classificationLabel(cls?: string | null): string {
  return cls || 'Insufficient Verified Data';
}

export function tradeReadinessBadge(status?: string | null): string {
  switch (status) {
    case 'TRADE_READY':
      return 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30';
    case 'RESEARCH_ONLY':
      return 'bg-amber-500/15 text-amber-300 border-amber-500/30';
    case 'INSUFFICIENT_VERIFIED_DATA':
      return 'bg-rose-500/15 text-rose-300 border-rose-500/30';
    default:
      return 'bg-slate-800 text-slate-400 border-slate-700';
  }
}

export function tradeReadinessLabel(status?: string | null): string {
  switch (status) {
    case 'TRADE_READY':
      return 'TRADE READY';
    case 'RESEARCH_ONLY':
      return 'RESEARCH ONLY';
    case 'INSUFFICIENT_VERIFIED_DATA':
      return 'DATA BLOCKED';
    default:
      return 'UNRATED';
  }
}

export function classificationBadge(cls?: string | null): string {
  switch (cls) {
    case 'Potentially Undervalued':
      return 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30';
    case 'Approximately Fairly Valued':
      return 'bg-sky-500/15 text-sky-300 border-sky-500/30';
    case 'Potentially Overvalued':
      return 'bg-rose-500/15 text-rose-300 border-rose-500/30';
    case 'High Uncertainty':
      return 'bg-amber-500/15 text-amber-300 border-amber-500/30';
    case 'Insufficient Verified Data':
      return 'bg-rose-500/15 text-rose-300 border-rose-500/30';
    default:
      return 'bg-slate-700/40 text-slate-300 border-slate-600/40';
  }
}

export const endpoints = {
  health: () => api.get('/health').then((r) => r.data),
  systemStatus: () => api.get('/system/status').then((r) => r.data),
  universe: () => api.get('/universe').then((r) => r.data),
  dashboard: () => api.get('/universe/dashboard').then((r) => r.data),
  company: (ticker: string) => api.get(`/companies/${ticker}`).then((r) => r.data),
  companyProvenance: (ticker: string, concept?: string, fiscal_year?: number) =>
    api.get(`/companies/${ticker}/provenance`, { params: { concept, fiscal_year } }).then((r) => r.data),
  financials: (ticker: string, basis?: string) =>
    api.get(`/financials/${ticker}`, { params: { basis } }).then((r) => r.data),
  ratios: (ticker: string, basis?: string) =>
    api.get(`/ratios/${ticker}`, { params: { basis } }).then((r) => r.data),
  shariahUniverse: () => api.get('/shariah').then((r) => r.data),
  valuation: (ticker: string): Promise<ValuationResponse> =>
    api.get<ValuationResponse>(`/valuation/${ticker}`).then((r) => r.data),
  simulateValuation: (ticker: string, payload: Record<string, number>) =>
    api.post(`/valuation/${ticker}/simulate`, payload).then((r) => r.data),
  sectors: () => api.get('/sectors').then((r) => r.data),
  compare: (tickers: string[]) =>
    api.get('/compare', { params: { tickers: tickers.join(',') } }).then((r) => r.data),
  screener: (params?: Record<string, string | number | boolean | undefined>): Promise<{ weights?: Record<string, number>; results: ScreenerRow[]; total_matched: number }> =>
    api.get('/screener', { params }).then((r) => r.data),
  marketMacro: () => api.get('/market/macro').then((r) => r.data),
  marketCompany: (ticker: string, limit = 504) =>
    api.get(`/market/${ticker}`, { params: { limit } }).then((r) => r.data),
  mlExperiments: () => api.get('/ml/experiments').then((r) => r.data),
  dataQuality: (severity?: string) =>
    api.get('/quality', { params: severity ? { severity } : undefined }).then((r) => r.data),
};
