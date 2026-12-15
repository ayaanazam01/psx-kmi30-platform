import { describe, expect, it } from 'vitest';
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Route,
  Routes,
  matchPath,
  useNavigate,
  useParams,
} from 'react-router-dom';
import {
  classificationBadge,
  classificationLabel,
  fmtNum,
  fmtPKR,
  fmtPKRCompact,
  fmtPct,
  fmtUpsidePct,
  formatFundamentalValue,
  sortNullLast,
  tradeReadinessBadge,
  tradeReadinessLabel,
} from '../api/client';

describe('PSX KMI-30 Frontend Formatters & Classification Helpers', () => {
  it('formats compact PKR amounts cleanly', () => {
    expect(fmtPKRCompact(null)).toBe('N/A');
    expect(fmtPKRCompact(2.5e12)).toBe('PKR 2.50T');
    expect(fmtPKRCompact(145.2e9)).toBe('PKR 145.20B');
    expect(fmtPKRCompact(-50.5e6)).toBe('-PKR 50.50M');
  });

  it('never coerces null, undefined, zero, or NaN fair values/upside to 0.00 PKR or NaN%', () => {
    expect(fmtPKR(null)).toBe('Withheld');
    expect(fmtPKR(undefined)).toBe('Withheld');
    expect(fmtPKR(0)).toBe('Withheld');
    expect(fmtPKR(Number.NaN)).toBe('Withheld');
    expect(fmtPKR(341.52)).toBe('PKR 341.52');

    expect(fmtUpsidePct(null)).toBe('—');
    expect(fmtUpsidePct(undefined)).toBe('—');
    expect(fmtUpsidePct(Number.NaN)).toBe('—');
    expect(fmtUpsidePct(0.5705)).toBe('+57.0%');
    expect(fmtUpsidePct(-0.5916)).toBe('-59.2%');
  });

  it('formats percentages and numbers with explicit N/A handling', () => {
    expect(fmtPct(0.254, 1)).toBe('25.4%');
    expect(fmtPct(undefined)).toBe('N/A');
    expect(fmtNum(1234.567, 2)).toBe('1,234.57');
  });

  it('returns distinct badge classes for valuation classifications including blocked tickers', () => {
    expect(classificationBadge('Potentially Undervalued')).toContain('emerald');
    expect(classificationBadge('Potentially Overvalued')).toContain('rose');
    expect(classificationBadge('Insufficient Verified Data')).toContain('rose');
    expect(classificationBadge('High Uncertainty')).toContain('amber');
    expect(classificationBadge('Insufficient Data')).toContain('slate');
  });

  it('sorts null and blocked rows strictly last in both ascending and descending directions', () => {
    const sample = [
      { ticker: 'OGDC', fair_value: null, upside_pct: null },
      { ticker: 'MLCF', fair_value: 163.22, upside_pct: 0.5705 },
      { ticker: 'EFERT', fair_value: null, upside_pct: null },
      { ticker: 'MEBL', fair_value: 227.15, upside_pct: -0.5916 },
      { ticker: 'SSGC', fair_value: 7.92, upside_pct: -0.6675 },
    ];

    const descFv = sortNullLast(sample, (r) => r.fair_value, 'desc');
    expect(descFv.map((r) => r.ticker)).toEqual(['MEBL', 'MLCF', 'SSGC', 'OGDC', 'EFERT']);

    const ascFv = sortNullLast(sample, (r) => r.fair_value, 'asc');
    expect(ascFv.map((r) => r.ticker)).toEqual(['SSGC', 'MLCF', 'MEBL', 'OGDC', 'EFERT']);

    const ascUpside = sortNullLast(sample, (r) => r.upside_pct, 'asc');
    expect(ascUpside.map((r) => r.ticker)).toEqual(['SSGC', 'MEBL', 'MLCF', 'OGDC', 'EFERT']);
  });

  it('formats multiple-style ratios as x and percentage-style ratios as % (never 185% for Current Ratio)', () => {
    expect(formatFundamentalValue('current_ratio', 'RATIO', 1.85)).toBe('1.85x');
    expect(formatFundamentalValue('debt_to_equity', 'RATIO', 0.45)).toBe('0.45x');
    expect(formatFundamentalValue('cfo_to_net_income', 'RATIO', 1.2)).toBe('1.20x');
    expect(formatFundamentalValue('gross_margin', 'RATIO', 0.254)).toBe('25.40%');
    expect(formatFundamentalValue('roe', 'RATIO', 0.2066)).toBe('20.66%');
    expect(formatFundamentalValue('receivables_days', 'DAYS', 42.34)).toBe('42.3 d');
    expect(formatFundamentalValue('ebitda', 'PKR', 50e9)).toBe('PKR 50.00B');
    expect(formatFundamentalValue('roe', 'RATIO', null)).toBe('N/A');
  });

  it('preserves honest valuation stance labels and distinct trade-readiness badges', () => {
    expect(classificationLabel('Potentially Undervalued')).toBe('Potentially Undervalued');
    expect(classificationLabel('Potentially Overvalued')).toBe('Potentially Overvalued');
    expect(classificationLabel(null)).toBe('Insufficient Verified Data');

    expect(tradeReadinessLabel('TRADE_READY')).toBe('TRADE READY');
    expect(tradeReadinessLabel('RESEARCH_ONLY')).toBe('RESEARCH ONLY');
    expect(tradeReadinessLabel('INSUFFICIENT_VERIFIED_DATA')).toBe('DATA BLOCKED');
    expect(tradeReadinessBadge('TRADE_READY')).toContain('emerald');
    expect(tradeReadinessBadge('RESEARCH_ONLY')).toContain('amber');
    expect(tradeReadinessBadge('INSUFFICIENT_VERIFIED_DATA')).toContain('rose');
  });

  it('keeps readiness status, valuation stance, and decision-support disclaimer cleanly distinct', () => {
    // FFL is TRADE_READY (data/model/liquidity verified) while Potentially Overvalued (-68%) — never a Buy tag
    expect(tradeReadinessLabel('TRADE_READY')).not.toContain('BUY');
    expect(classificationLabel('Potentially Overvalued')).toBe('Potentially Overvalued');
    expect(classificationLabel('Approximately Fairly Valued')).toBe('Approximately Fairly Valued');
    expect(classificationBadge('Approximately Fairly Valued')).toContain('sky');
  });

  it('maintains react-router-dom v7 API compatibility and safe trailing-slash path matching', () => {
    expect(BrowserRouter).toBeDefined();
    expect(Routes).toBeDefined();
    expect(Route).toBeDefined();
    expect(Navigate).toBeDefined();
    expect(NavLink).toBeDefined();
    expect(Link).toBeDefined();
    expect(useNavigate).toBeDefined();
    expect(useParams).toBeDefined();

    expect(matchPath('/valuation/:ticker', '/valuation/PSO')?.params.ticker).toBe('PSO');
    expect(matchPath('/financials/:ticker', '/financials/LUCK/')?.params.ticker).toBe('LUCK');
    expect(matchPath('/valuation/:ticker', '/valuation/' + '/'.repeat(2000))).toBeNull();
  });
});
