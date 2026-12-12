"""
Phase 7: Transparent Multi-Factor Quantitative Ranking & Screening Engine.

Computes winsorized cross-sectional percentile ranks (0-100) across 8 explainable dimensions:
- Cash Flow Quality (20%): CFO / Net Income + FCF Margin + Low Sloan Accruals
- Growth (20%): YoY Revenue Growth + YoY Net Income Growth + 3Y Revenue CAGR
- Value (16%): Valuation Margin of Safety + Earnings Yield (1/PE)
- Quality (14%): ROE + ROA + Piotroski F-Score
- Momentum (10%): 6M + 12M split/dividend-adjusted Price Momentum
- Balance Sheet Health (7%): Low Debt/Equity + Current Ratio + Altman Z'
- Dividend Sustainability (7%): Dividend Yield + Earnings Coverage
- Low Volatility (6%): Inverse 1Y Annualized Volatility & Inverse Beta
Weights normalize cleanly over available dimensions (never zero-imputing missing factors).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from sqlalchemy.orm import Session

from backend.app.db.session import SessionLocal
from backend.app.models.company import Company, Sector
from backend.app.models.fundamental_metric import FundamentalMetric
from backend.app.models.quant import FactorScore
from backend.app.models.valuation import ValuationRun
from backend.app.services.ratios.fundamental_engine import compute_company_ttm_snapshot

logger = logging.getLogger(__name__)
_ROOT_DIR = Path(__file__).resolve().parents[4]
MARKET_SUMMARY_PATH = _ROOT_DIR / "data/processed/market_summary.json"
QUANT_RANKING_PATH = _ROOT_DIR / "data/processed/quant_ranking.json"

FACTOR_WEIGHTS = {
    "cash_flow_score": 0.20,
    "growth_score": 0.20,
    "value_score": 0.16,
    "quality_score": 0.14,
    "momentum_score": 0.10,
    "balance_sheet_score": 0.07,
    "dividend_score": 0.07,
    "low_volatility_score": 0.06,
}


def _percentile_ranks(values: Dict[str, Optional[float]], higher_is_better: bool = True) -> Dict[str, Optional[float]]:
    """Compute winsorized [0, 100] percentile ranks for non-null entries."""
    valid = [(k, float(v)) for k, v in values.items() if v is not None and not np.isnan(v) and not np.isinf(v)]
    out: Dict[str, Optional[float]] = {k: None for k in values}
    if not valid:
        return out
    arr = np.array([v for _, v in valid], dtype=float)
    # 5%-95% winsorization if >= 5 samples
    if len(arr) >= 5:
        lo, hi = np.percentile(arr, 5), np.percentile(arr, 95)
        valid = [(k, float(np.clip(v, lo, hi))) for k, v in valid]

    # Sort ascending
    sorted_items = sorted(valid, key=lambda kv: kv[1], reverse=not higher_is_better)
    n = len(sorted_items)
    if n == 1:
        out[sorted_items[0][0]] = 50.0
        return out
    for idx, (k, _) in enumerate(sorted_items):
        out[k] = round((idx / (n - 1)) * 100.0, 2)
    return out


def _blend_subscores(sub_maps: List[Dict[str, Optional[float]]], tickers: List[str]) -> Dict[str, Optional[float]]:
    out: Dict[str, Optional[float]] = {}
    for t in tickers:
        vals = [m[t] for m in sub_maps if m.get(t) is not None]
        out[t] = round(float(np.mean(vals)), 2) if vals else None
    return out


def run_quant_scoring() -> Dict[str, Any]:
    market_map = {}
    if MARKET_SUMMARY_PATH.exists():
        try:
            market_map = json.loads(MARKET_SUMMARY_PATH.read_text(encoding="utf-8")).get("companies", {}) or {}
        except Exception:
            market_map = {}

    db: Session = SessionLocal()
    try:
        rows = db.query(Company, Sector).join(Sector, Company.sector_id == Sector.id).order_by(Company.ticker).all()
        tickers = [c.ticker for c, _ in rows]

        # Extract raw signal dictionaries per ticker
        raw: Dict[str, Dict[str, Any]] = {}
        for comp, sec in rows:
            t = comp.ticker
            latest = (
                db.query(FundamentalMetric.fiscal_year, FundamentalMetric.basis)
                .filter(FundamentalMetric.company_id == comp.id)
                .order_by(FundamentalMetric.fiscal_year.desc())
                .first()
            )
            mmap: Dict[str, Optional[float]] = {}
            if latest:
                fy, basis = latest
                frows = (
                    db.query(FundamentalMetric)
                    .filter(
                        FundamentalMetric.company_id == comp.id,
                        FundamentalMetric.fiscal_year == fy,
                        FundamentalMetric.basis == basis,
                    )
                    .all()
                )
                mmap = {r.metric_code: (r.value if r.is_applicable else None) for r in frows}

            vbase = (
                db.query(ValuationRun)
                .filter(
                    ValuationRun.company_id == comp.id,
                    ValuationRun.model_type == "COMPOSITE",
                    ValuationRun.scenario == "BASE",
                )
                .first()
            )
            mkt = market_map.get(t, {})
            ttm = compute_company_ttm_snapshot(db, comp, sec.code, market_price_pkr=comp.latest_price_pkr)
            ttm_pe = ttm.get("ttm_pe") if ttm.get("has_ttm") else None
            ey = (1.0 / ttm_pe) if (ttm_pe and ttm_pe > 0) else ((1.0 / comp.psx_pe_ttm) if (comp.psx_pe_ttm and comp.psx_pe_ttm > 0) else None)
            fcf_pat = ttm.get("fcf_to_pat_conversion") if ttm.get("has_ttm") else mmap.get("cfo_to_net_income")
            roe_val = ttm.get("ttm_roe") if (ttm.get("has_ttm") and ttm.get("ttm_roe") is not None) else mmap.get("roe")

            raw[t] = {
                "company": comp,
                "sector": sec,
                "mos": vbase.margin_of_safety if (vbase and vbase.is_applicable) else None,
                "dq": vbase.data_quality_score if vbase else None,
                "ey": ey,
                "roe": roe_val,
                "roa": mmap.get("roa"),
                "npm": mmap.get("net_profit_margin"),
                "f_score": mmap.get("piotroski_f_score"),
                "m_score": mmap.get("beneish_m_score"),
                "z_score": mmap.get("altman_z_prime"),
                "sloan": mmap.get("sloan_accrual_ratio"),
                "rev_g": mmap.get("revenue_growth_yoy"),
                "ni_g": mmap.get("net_income_growth_yoy"),
                "cagr_3y": mmap.get("revenue_cagr_3y"),
                "de": mmap.get("debt_to_equity"),
                "cr": mmap.get("current_ratio"),
                "cfo_ni": fcf_pat if fcf_pat is not None else mmap.get("cfo_to_net_income"),
                "fcf_m": mmap.get("fcf_margin"),
                "div_y": mmap.get("dividend_yield"),
                "div_cov": mmap.get("dividend_coverage_earnings"),
                "mom_6m": mkt.get("return_6m"),
                "mom_12m": mkt.get("return_12m"),
                "vol": mkt.get("annualized_volatility"),
                "beta": mkt.get("blume_adjusted_beta"),
            }

        # Compute 8 Factor Pillar Scores
        value_score = _blend_subscores([
            _percentile_ranks({t: raw[t]["mos"] for t in tickers}, True),
            _percentile_ranks({t: raw[t]["ey"] for t in tickers}, True),
        ], tickers)

        quality_score = _blend_subscores([
            _percentile_ranks({t: raw[t]["roe"] for t in tickers}, True),
            _percentile_ranks({t: raw[t]["roa"] for t in tickers}, True),
            _percentile_ranks({t: raw[t]["f_score"] for t in tickers}, True),
        ], tickers)

        growth_score = _blend_subscores([
            _percentile_ranks({t: raw[t]["rev_g"] for t in tickers}, True),
            _percentile_ranks({t: raw[t]["ni_g"] for t in tickers}, True),
            _percentile_ranks({t: raw[t]["cagr_3y"] for t in tickers}, True),
        ], tickers)

        balance_sheet_score = _blend_subscores([
            _percentile_ranks({t: raw[t]["de"] for t in tickers}, False),  # Lower D/E better
            _percentile_ranks({t: raw[t]["cr"] for t in tickers}, True),
            _percentile_ranks({t: raw[t]["z_score"] for t in tickers}, True),
        ], tickers)

        cash_flow_score = _blend_subscores([
            _percentile_ranks({t: raw[t]["cfo_ni"] for t in tickers}, True),
            _percentile_ranks({t: raw[t]["fcf_m"] for t in tickers}, True),
            _percentile_ranks({t: abs(raw[t]["sloan"]) if raw[t]["sloan"] is not None else None for t in tickers}, False),
        ], tickers)

        dividend_score = _blend_subscores([
            _percentile_ranks({t: raw[t]["div_y"] for t in tickers}, True),
            _percentile_ranks({t: raw[t]["div_cov"] for t in tickers}, True),
        ], tickers)

        momentum_score = _blend_subscores([
            _percentile_ranks({t: raw[t]["mom_6m"] for t in tickers}, True),
            _percentile_ranks({t: raw[t]["mom_12m"] for t in tickers}, True),
        ], tickers)

        low_vol_score = _blend_subscores([
            _percentile_ranks({t: raw[t]["vol"] for t in tickers}, False),
            _percentile_ranks({t: raw[t]["beta"] for t in tickers}, False),
        ], tickers)

        factor_maps = {
            "value_score": value_score,
            "quality_score": quality_score,
            "growth_score": growth_score,
            "balance_sheet_score": balance_sheet_score,
            "cash_flow_score": cash_flow_score,
            "dividend_score": dividend_score,
            "momentum_score": momentum_score,
            "low_volatility_score": low_vol_score,
        }

        scored: List[Dict[str, Any]] = []
        for t in tickers:
            num = 0.0
            den = 0.0
            dims_avail = 0
            for fkey, weight in FACTOR_WEIGHTS.items():
                sc = factor_maps[fkey][t]
                if sc is not None:
                    num += sc * weight
                    den += weight
                    dims_avail += 1
            comp_score = round(num / den, 2) if den > 0 else 0.0
            completeness = round(dims_avail / len(FACTOR_WEIGHTS), 3)
            scored.append({
                "ticker": t,
                "company": raw[t]["company"],
                "sector": raw[t]["sector"],
                "composite_score": comp_score,
                "completeness": completeness,
                "value_score": value_score[t] or 50.0,
                "quality_score": quality_score[t] or 50.0,
                "momentum_score": momentum_score[t] or 50.0,
                "low_volatility_score": low_vol_score[t] or 50.0,
                "growth_score": growth_score[t],
                "balance_sheet_score": balance_sheet_score[t],
                "cash_flow_score": cash_flow_score[t],
                "dividend_score": dividend_score[t],
                "raw": raw[t],
            })

        scored.sort(key=lambda x: (-x["composite_score"], x["ticker"]))

        # Assign KMI-30 Rank and Sector Rank
        sec_counters: Dict[str, int] = {}
        as_of = dt.date.today()

        db.query(FactorScore).delete()
        db.commit()

        out_rows: List[Dict[str, Any]] = []
        for idx, item in enumerate(scored, start=1):
            sec_code = item["sector"].code
            sec_counters[sec_code] = sec_counters.get(sec_code, 0) + 1
            s_rank = sec_counters[sec_code]
            r = item["raw"]

            f_row = FactorScore(
                company_id=item["company"].id,
                as_of_date=as_of,
                methodology_version="v2.0.0",
                value_score=item["value_score"],
                quality_score=item["quality_score"],
                momentum_score=item["momentum_score"],
                low_volatility_score=item["low_volatility_score"],
                growth_score=item["growth_score"],
                balance_sheet_score=item["balance_sheet_score"],
                cash_flow_score=item["cash_flow_score"],
                dividend_score=item["dividend_score"],
                data_completeness_score=item["completeness"],
                composite_score=item["composite_score"],
                kmi30_rank=idx,
                sector_rank=s_rank,
                beneish_m_score=round(r["m_score"], 4) if r["m_score"] is not None else None,
                altman_z_prime=round(r["z_score"], 4) if r["z_score"] is not None else None,
                sloan_accrual_ratio=round(r["sloan"], 4) if r["sloan"] is not None else None,
                piotroski_f_score=int(r["f_score"]) if r["f_score"] is not None else None,
                components_json=json.dumps({
                    "weights": FACTOR_WEIGHTS,
                    "margin_of_safety": r["mos"],
                    "earnings_yield": round(r["ey"], 4) if r["ey"] else None,
                    "roe": r["roe"],
                    "return_12m": r["mom_12m"],
                    "annualized_volatility": r["vol"],
                }),
            )
            db.add(f_row)
            out_rows.append({
                "kmi30_rank": idx,
                "sector_rank": s_rank,
                "ticker": item["ticker"],
                "sector": sec_code,
                "composite_score": item["composite_score"],
                "value_score": item["value_score"],
                "quality_score": item["quality_score"],
                "growth_score": item["growth_score"],
                "balance_sheet_score": item["balance_sheet_score"],
                "cash_flow_score": item["cash_flow_score"],
                "dividend_score": item["dividend_score"],
                "momentum_score": item["momentum_score"],
                "low_volatility_score": item["low_volatility_score"],
                "completeness": item["completeness"],
            })

        db.commit()
        payload = {
            "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "weights": FACTOR_WEIGHTS,
            "ranking": out_rows,
        }
        return payload
    finally:
        db.close()


if __name__ == "__main__":
    res = run_quant_scoring()
    for row in res["ranking"][:10]:
        print(f"#{row['kmi30_rank']:2d} {row['ticker']:8s} score={row['composite_score']:5.1f} val={row['value_score']:5.1f} qual={row['quality_score']:5.1f}")
