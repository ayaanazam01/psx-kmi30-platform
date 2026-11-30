import { describe, expect, it } from 'vitest';
import {
  classificationBadge,
  fmtNum,
  fmtPKR,
  fmtPKRCompact,
  fmtPct,
  fmtUpsidePct,
  sortNullLast,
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
});
