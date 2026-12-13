"""
Phase 2 (Upgraded): Hybrid Primary PDF Financial Statement Extractor & Validation Engine.

Upgrades:
- Unicode NFKC normalization (resolves fi/fl ligatures in titles/labels).
- 2-up landscape spread splitting (side-by-side financial statements).
- Garbled font CMap detection -> selective 300-DPI coordinate-aware Tesseract OCR.
- Full-page (top + bottom footer) scale detection & reported_unit tracking.
- ICAP Levy vs. Income Tax separation (profit_before_levy_and_tax, levy_final_tax,
  profit_before_tax, income_tax) with hard negative guards.
- BS section context guards (Authorised Capital, Revaluation Surplus, Equity & Liabilities).
- Typographic dot-for-comma repair with raw_value_text / proposed_value / identity proof.
- Sector-aware 3-state validation classification (VERIFIED, REVIEW_REQUIRED, REJECTED)
  including Commercial Bank routing and strict Cash Flow continuity & cross-statement checks.
"""
from __future__ import annotations

import calendar
import concurrent.futures
import hashlib
import json
import logging
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pymupdf as fitz
from PIL import Image, ImageOps
import pytesseract

logger = logging.getLogger(__name__)

TESSERACT_DEFAULT_EXE = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
if os.path.exists(TESSERACT_DEFAULT_EXE):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_DEFAULT_EXE

BANK_SECTOR_CODES = {"COMMERCIAL_BANKS", "Commercial Banks"}

# ---------------------------------------------------------------------------
# Canonical Chart of Accounts (COA) Mapping
# Supports Industrial/Corporate and Islamic Commercial Banks (MEBL)
# ---------------------------------------------------------------------------

PL_EXACT_AND_PRIORITY: List[Tuple[str, str]] = [
    ("gross sales", "turnover_gross"),
    ("gross turnover", "turnover_gross"),
    ("gross revenue", "turnover_gross"),
    ("sales tax", "sales_tax_excise"),
    ("federal excise", "sales_tax_excise"),
    ("net sales", "turnover_net"),
    ("sales - net", "turnover_net"),
    ("sales- net", "turnover_net"),
    ("sales-net", "turnover_net"),
    ("sales – net", "turnover_net"),
    ("net turnover", "turnover_net"),
    ("net revenue", "turnover_net"),
    ("turnover - net", "turnover_net"),
    ("turnover", "turnover_net"),
    ("revenue - net", "turnover_net"),
    ("revenue- net", "turnover_net"),
    ("revenue-net", "turnover_net"),
    ("revenue from contracts", "turnover_net"),
    ("deferred revenue", "other_operating_income"),
    ("revenue", "turnover_net"),
    ("mark-up / return / interest earned", "turnover_net"),
    ("mark-up/return/interest earned", "turnover_net"),
    ("profit / return earned", "turnover_net"),
    ("profit/return earned", "turnover_net"),
    ("markup earned", "turnover_net"),
    ("mark-up earned", "turnover_net"),
    ("profit earned", "turnover_net"),
    ("mark-up / return / interest expensed", "cost_of_sales"),
    ("mark-up/return/interest expensed", "cost_of_sales"),
    ("profit / return expensed", "cost_of_sales"),
    ("profit/return expensed", "cost_of_sales"),
    ("return on deposits", "cost_of_sales"),
    ("net mark-up / interest income", "gross_profit"),
    ("net mark-up/interest income", "gross_profit"),
    ("net mark-up / return / interest income", "gross_profit"),
    ("net profit / return", "gross_profit"),
    ("net profit/return", "gross_profit"),
    ("net spread earned", "gross_profit"),
    ("total income", "total_bank_income"),
    ("cost of products sold", "cost_of_sales"),
    ("cost of sales", "cost_of_sales"),
    ("cost of goods sold", "cost_of_sales"),
    ("cost of revenue", "cost_of_sales"),
    ("cost of services", "cost_of_sales"),
    ("gross profit", "gross_profit"),
    ("gross loss", "gross_profit"),
    ("distribution and marketing", "distribution_cost"),
    ("distribution cost", "distribution_cost"),
    ("selling and distribution", "distribution_cost"),
    ("selling expenses", "distribution_cost"),
    ("administrative and distribution expenses", "operating_expenses"),
    ("administrative expenses", "admin_expenses"),
    ("general and administrative", "admin_expenses"),
    ("general and administration", "admin_expenses"),
    ("admin expenses", "admin_expenses"),
    ("operating expenses", "operating_expenses"),
    ("royalties and other levies", "cost_of_sales"),
    ("royalties and other", "cost_of_sales"),
    ("share of profit of associates", "associate_income"),
    ("share of loss of associates", "associate_income"),
    ("share of (loss) / profit of associates", "associate_income"),
    ("share of profit from associates", "associate_income"),
    ("share of profit in associates", "associate_income"),
    ("share of loss in associates", "associate_income"),
    ("share of (loss) / profit in associates", "associate_income"),
    ("other operating income", "other_operating_income"),
    ("other income", "other_operating_income"),
    ("other operating expenses", "other_operating_expenses"),
    ("other expenses", "other_operating_expenses"),
    ("operating profit", "operating_profit_ebit"),
    ("profit from operations", "operating_profit_ebit"),
    ("operating income", "operating_profit_ebit"),
    ("operating loss", "operating_profit_ebit"),
    ("profit before provisions", "operating_profit_ebit"),
    ("finance cost", "finance_cost"),
    ("finance charges", "finance_cost"),
    ("financial charges", "finance_cost"),
    # Equity-method associate / JV share (must be tracked separately from core operating profit)
    ("share of profit - joint ventures and associates", "share_of_profit_associates"),
    ("share of profit – joint ventures and associates", "share_of_profit_associates"),
    ("share of profit from associates and joint ventures", "share_of_profit_associates"),
    ("share of profit of associates and joint ventures", "share_of_profit_associates"),
    ("share of profit/(loss) of associates", "share_of_profit_associates"),
    ("share of profit / (loss) of associates", "share_of_profit_associates"),
    ("share of profit of associates", "share_of_profit_associates"),
    ("share of profit from associates", "share_of_profit_associates"),
    ("share of profit of equity accounted", "share_of_profit_associates"),
    ("share of profit from equity accounted", "share_of_profit_associates"),
    ("share of profit in associates", "share_of_profit_associates"),
    ("share of results of associates", "share_of_profit_associates"),
    ("share of net profit of associates", "share_of_profit_associates"),
    ("share of profit from joint ventures", "share_of_profit_associates"),
    ("share of profit of joint ventures", "share_of_profit_associates"),
    # ICAP Levy / Final Tax separation (FY2024+ IAS 12 / IFRIC 21)
    ("profit before levy and taxation", "profit_before_levy_and_tax"),
    ("profit/(loss) before levy and taxation", "profit_before_levy_and_tax"),
    ("profit / (loss) before levy and taxation", "profit_before_levy_and_tax"),
    ("profit before levy and income tax", "profit_before_levy_and_tax"),
    ("profit before levies and income taxes", "profit_before_levy_and_tax"),
    ("profit before levies and income tax", "profit_before_levy_and_tax"),
    ("profit before income tax and levies", "profit_before_levy_and_tax"),
    ("profit before income taxes and final taxes", "profit_before_levy_and_tax"),
    ("profit before final taxes and income tax", "profit_before_levy_and_tax"),
    ("profit before final tax and income tax", "profit_before_levy_and_tax"),
    ("profit before taxation, minimum tax", "profit_before_levy_and_tax"),
    ("profit before taxation and minimum tax", "profit_before_levy_and_tax"),
    ("loss before levy and taxation", "profit_before_levy_and_tax"),
    ("loss before levy and income tax", "profit_before_levy_and_tax"),
    ("loss before levies and income tax", "profit_before_levy_and_tax"),
    ("profit before income tax, minimum tax and final tax", "profit_before_levy_and_tax"),
    ("profit/(loss) before taxation and levies", "profit_before_levy_and_tax"),
    ("profit / (loss) before taxation and levies", "profit_before_levy_and_tax"),
    ("profit before taxation and levies", "profit_before_levy_and_tax"),
    ("profit before taxation and levy", "profit_before_levy_and_tax"),
    ("profit before tax and levy", "profit_before_levy_and_tax"),
    ("loss before taxation and levy", "profit_before_levy_and_tax"),
    ("levy / final taxation", "levy_final_tax"),
    ("levy/final taxation", "levy_final_tax"),
    ("final and minimum taxes - levies", "levy_final_tax"),
    ("final and minimum taxes", "levy_final_tax"),
    ("final and minimum tax", "levy_final_tax"),
    ("minimum tax differential", "levy_final_tax"),
    ("provision for levies", "levy_final_tax"),
    ("levy - final tax", "levy_final_tax"),
    ("levy and final tax", "levy_final_tax"),
    ("final taxes", "levy_final_tax"),
    ("levies", "levy_final_tax"),
    ("levy", "levy_final_tax"),
    # Standard PBT
    ("profit/(loss) before taxation", "profit_before_tax"),
    ("profit / (loss) before taxation", "profit_before_tax"),
    ("profit/(loss) before income tax", "profit_before_tax"),
    ("profit / (loss) before income tax", "profit_before_tax"),
    ("profit before taxation", "profit_before_tax"),
    ("profit before income taxes", "profit_before_tax"),
    ("profit before income tax", "profit_before_tax"),
    ("profit before tax", "profit_before_tax"),
    ("loss before taxation", "profit_before_tax"),
    ("loss before income tax", "profit_before_tax"),
    ("loss before tax", "profit_before_tax"),
    ("income before tax", "profit_before_tax"),
    # Income Tax (distinct from pre-tax / levy subtotals)
    ("provision for taxation", "income_tax"),
    ("provision for income taxes", "income_tax"),
    ("taxation - income tax", "income_tax"),
    ("taxation - net", "income_tax"),
    ("income tax expense", "income_tax"),
    ("income tax", "income_tax"),
    ("taxation", "income_tax"),
    # Profit After Tax
    ("profit/(loss) after taxation", "profit_after_tax"),
    ("profit / (loss) after taxation", "profit_after_tax"),
    ("profit after taxation", "profit_after_tax"),
    ("profit after income taxes", "profit_after_tax"),
    ("profit after income tax", "profit_after_tax"),
    ("loss after income tax", "profit_after_tax"),
    ("profit / (loss) after income tax", "profit_after_tax"),
    ("profit/(loss) after income tax", "profit_after_tax"),
    ("profit after tax", "profit_after_tax"),
    ("net profit for the year", "profit_after_tax"),
    ("net profit after taxation for the year from continuing operations", "profit_after_tax"),
    ("profit / (loss) for the year", "profit_after_tax"),
    ("profit/(loss) for the year", "profit_after_tax"),
    ("profit / (loss) for the period", "profit_after_tax"),
    ("profit/(loss) for the period", "profit_after_tax"),
    ("profit for the year", "profit_after_tax"),
    ("profit for the period", "profit_after_tax"),
    ("loss for the year", "profit_after_tax"),
    ("loss for the period", "profit_after_tax"),
    ("net profit", "profit_after_tax"),
    ("attributable to: owners", "profit_attributable_owners"),
    ("equity holders of the holding company", "profit_attributable_owners"),
    ("equity holders of the parent", "profit_attributable_owners"),
    ("shareholders of the parent", "profit_attributable_owners"),
    ("non-controlling interest", "non_controlling_interest_pl"),
    ("non - controlling interest", "non_controlling_interest_pl"),
    # EPS
    ("earnings per share - diluted", "eps_diluted"),
    ("diluted earnings per share", "eps_diluted"),
    ("earnings per share - basic and diluted", "eps_basic"),
    ("earnings / (loss) per share - basic and diluted", "eps_basic"),
    ("earnings per share - basic", "eps_basic"),
    ("basic earnings per share", "eps_basic"),
    ("basic and diluted earnings per share", "eps_basic"),
    ("basic / diluted earnings per share", "eps_basic"),
    ("earnings per share", "eps_basic"),
]

BS_EXACT_AND_PRIORITY: List[Tuple[str, Optional[str]]] = [
    ("total assets", "total_assets"),
    ("total non-current assets", "non_current_assets"),
    ("total non current assets", "non_current_assets"),
    ("non-current assets", "non_current_assets_header"),
    ("non current assets", "non_current_assets_header"),
    ("total current assets", "current_assets"),
    ("current assets", "current_assets_header"),
    # Must precede ppe/fixed assets so equity revaluation reserves never map to PPE
    ("surplus on revaluation of", "revaluation_reserve"),
    ("revaluation surplus", "revaluation_reserve"),
    ("property, plant and equipment", "ppe"),
    ("property and equipment", "ppe"),
    ("operating fixed assets", "ppe"),
    ("fixed assets", "ppe"),
    ("intangible assets", "intangibles"),
    ("intangibles", "intangibles"),
    ("right-of-use assets", "rou_assets"),
    ("right of use assets", "rou_assets"),
    ("long-term investments", "long_term_investments"),
    ("long term investments", "long_term_investments"),
    ("investments - net", "investments"),
    ("investments", "investments"),
    ("islamic financing and related assets", "advances"),
    ("advances - net", "advances"),
    ("advances", "advances"),
    ("deposits and other accounts", "deposits"),
    ("stores, spares and loose tools", "stores_spares"),
    ("stores, spare parts", "stores_spares"),
    ("stores and spares", "stores_spares"),
    ("stock-in-trade", "inventory"),
    ("stock in trade", "inventory"),
    ("inventories", "inventory"),
    ("trade debts", "trade_debts"),
    ("trade receivables", "trade_debts"),
    ("short-term investments", "short_term_investments"),
    ("short term investments", "short_term_investments"),
    ("cash and balances with treasury banks", "cash_and_equivalents"),
    ("balances with other banks", "cash_other_banks"),
    ("cash and bank balances", "cash_and_equivalents"),
    ("cash and cash equivalents", "cash_and_equivalents"),
    # Equity & Liabilities Grand Total must precede total_liabilities / total_equity
    ("total equity and liabilities", "total_equity_and_liabilities"),
    ("total shareholders' equity and liabilities", "total_equity_and_liabilities"),
    ("total liabilities and equity", "total_equity_and_liabilities"),
    ("equity and liabilities", None),
    ("shareholders' equity", "total_equity_header"),
    ("total shareholders' equity", "total_equity"),
    ("share capital and reserves", "total_equity_header"),
    ("issued, subscribed and paid-up capital", "share_capital"),
    ("issued, subscribed and paid up capital", "share_capital"),
    ("share capital", "share_capital"),
    ("unappropriated profit", "retained_earnings"),
    ("accumulated loss", "retained_earnings"),
    ("revenue reserves", "revenue_reserves"),
    ("total equity", "total_equity"),
    ("net assets", "total_equity"),
    ("equity attributable to owners", "equity_attributable_owners"),
    ("equity attributable to equity holders", "equity_attributable_owners"),
    ("non-controlling interest", "non_controlling_interest"),
    ("non - controlling interest", "non_controlling_interest"),
    ("total non-current liabilities", "non_current_liabilities"),
    ("total non current liabilities", "non_current_liabilities"),
    ("non-current liabilities", "non_current_liabilities_header"),
    ("non current liabilities", "non_current_liabilities_header"),
    ("total current liabilities", "current_liabilities"),
    ("current liabilities", "current_liabilities_header"),
    ("total liabilities", "total_liabilities"),
    ("deferred taxation", "deferred_tax_liability"),
    ("deferred tax liability", "deferred_tax_liability"),
    # Debt classifications (both hyphenated and space-separated)
    ("current maturity of long-term", "current_portion_lt_debt"),
    ("current maturity of long term", "current_portion_lt_debt"),
    ("current portion of long-term", "current_portion_lt_debt"),
    ("current portion of long term", "current_portion_lt_debt"),
    ("current portion of diminishing", "current_portion_lt_debt"),
    ("long-term financing", "long_term_borrowings"),
    ("long term financing", "long_term_borrowings"),
    ("long-term loans", "long_term_borrowings"),
    ("long term loans", "long_term_borrowings"),
    ("long-term borrowings", "long_term_borrowings"),
    ("long term borrowings", "long_term_borrowings"),
    ("diminishing musharakah", "long_term_borrowings"),
    ("lease liabilities", "lease_liabilities"),
    ("short-term borrowings", "short_term_borrowings"),
    ("short term borrowings", "short_term_borrowings"),
    ("short-term financing", "short_term_borrowings"),
    ("running finance", "short_term_borrowings"),
    ("bills payable", "bills_payable"),
    ("due to financial institutions", "due_to_financial_institutions"),
    ("trade and other payables", "trade_payables"),
]

CF_EXACT_AND_PRIORITY: List[Tuple[str, str]] = [
    ("net cash generated from operating activities", "net_cash_cfo"),
    ("net cash from operating activities", "net_cash_cfo"),
    ("net cash inflow from operating activities", "net_cash_cfo"),
    ("net cash flow from operating activities", "net_cash_cfo"),
    ("net cash flows from operating activities", "net_cash_cfo"),
    ("net cash used in operating activities", "net_cash_cfo"),
    ("net cash (used in) / generated from operating activities", "net_cash_cfo"),
    ("net cash generated from / (used in) operating activities", "net_cash_cfo"),
    ("net cash generated from / (utilized in) operating activities", "net_cash_cfo"),
    ("net cash (utilized in) / generated from operating activities", "net_cash_cfo"),
    ("net cash flows (used in) / generated from operating activities", "net_cash_cfo"),
    ("net cash flows generated from / (used in) operating activities", "net_cash_cfo"),
    ("net cash (outflow) / inflow from operating activities", "net_cash_cfo"),
    ("net cash inflow / (outflow) from operating activities", "net_cash_cfo"),
    ("net cash from / (used in) operating activities", "net_cash_cfo"),
    ("cash generated from operating activities", "net_cash_cfo"),
    ("cash flows from operating activities - net", "net_cash_cfo"),
    ("cash generated from operations", "cash_generated_from_operations"),
    ("cash (used in) / generated from operations", "cash_generated_from_operations"),
    ("cash (utilized in) / generated from operations", "cash_generated_from_operations"),
    ("finance cost paid", "finance_cost_paid"),
    ("finance costs paid", "finance_cost_paid"),
    ("mark-up paid", "finance_cost_paid"),
    ("income tax paid", "taxes_paid"),
    ("taxes paid", "taxes_paid"),
    ("taxes and levy paid", "taxes_paid"),
    ("net cash generated from investing activities", "net_cash_cfi"),
    ("net cash from investing activities", "net_cash_cfi"),
    ("net cash flow from investing activities", "net_cash_cfi"),
    ("net cash flows from investing activities", "net_cash_cfi"),
    ("net cash used in investing activities", "net_cash_cfi"),
    ("net cash outflow from investing activities", "net_cash_cfi"),
    ("net cash inflow from investing activities", "net_cash_cfi"),
    ("net cash (used in) / generated from investing activities", "net_cash_cfi"),
    ("net cash generated from / (used in) investing activities", "net_cash_cfi"),
    ("capital expenditure", "capex"),
    ("fixed capital expenditure", "capex"),
    ("purchase of property, plant and equipment", "capex"),
    ("additions to property, plant and equipment", "capex"),
    ("purchase of operating fixed assets", "capex"),
    ("acquisition of property, plant and equipment", "capex"),
    ("additions to fixed assets", "capex"),
    ("depreciation, depletion and amortisation", "depreciation_amortisation"),
    ("depreciation, depletion and amortization", "depreciation_amortisation"),
    ("depreciation and amortisation", "depreciation_amortisation"),
    ("depreciation and amortization", "depreciation_amortisation"),
    ("depreciation on property, plant and equipment", "depreciation_amortisation"),
    ("depreciation of property, plant and equipment", "depreciation_amortisation"),
    ("depreciation on operating fixed assets", "depreciation_amortisation"),
    ("depreciation on right-of-use assets", "depreciation_amortisation"),
    ("depreciation on right of use assets", "depreciation_amortisation"),
    ("depreciation of right-of-use assets", "depreciation_amortisation"),
    ("amortisation of intangible assets", "depreciation_amortisation"),
    ("amortization of intangible assets", "depreciation_amortisation"),
    ("amortisation on intangible", "depreciation_amortisation"),
    ("amortization on intangible", "depreciation_amortisation"),
    ("amortisation of intangibles", "depreciation_amortisation"),
    ("amortization of intangibles", "depreciation_amortisation"),
    ("depletion of oil and gas", "depreciation_amortisation"),
    ("amortisation of development and decommissioning", "depreciation_amortisation"),
    ("amortization of development and decommissioning", "depreciation_amortisation"),
    ("depreciation", "depreciation_amortisation"),
    ("amortisation", "depreciation_amortisation"),
    ("amortization", "depreciation_amortisation"),
    ("net cash generated from financing activities", "net_cash_cff"),
    ("net cash from financing activities", "net_cash_cff"),
    ("net cash flow from financing activities", "net_cash_cff"),
    ("net cash flows from financing activities", "net_cash_cff"),
    ("net cash used in financing activities", "net_cash_cff"),
    ("net cash outflow from financing activities", "net_cash_cff"),
    ("net cash inflow from financing activities", "net_cash_cff"),
    ("net cash (used in) / generated from financing activities", "net_cash_cff"),
    ("net cash generated from / (used in) financing activities", "net_cash_cff"),
    ("dividends paid", "dividends_paid"),
    ("dividend paid", "dividends_paid"),
    ("net increase in cash and cash equivalents", "net_change_in_cash"),
    ("net decrease in cash and cash equivalents", "net_change_in_cash"),
    ("net increase / (decrease) in cash", "net_change_in_cash"),
    ("net (decrease) / increase in cash", "net_change_in_cash"),
    ("net change in cash and cash equivalents", "net_change_in_cash"),
    ("increase in cash and cash equivalents", "net_change_in_cash"),
    ("decrease in cash and cash equivalents", "net_change_in_cash"),
    ("cash and cash equivalents at the beginning", "cash_beginning"),
    ("cash and cash equivalents at beginning", "cash_beginning"),
    ("cash and cash equivalents at the end", "cash_ending"),
    ("cash and cash equivalents at end", "cash_ending"),
]

_BS_ASSET_CONCEPTS = {
    "ppe", "intangibles", "rou_assets", "long_term_investments", "investments",
    "advances", "stores_spares", "inventory", "trade_debts", "short_term_investments",
    "cash_and_equivalents", "cash_other_banks", "current_assets", "non_current_assets",
}
_BS_EQUITY_LIAB_CONCEPTS = {
    "share_capital", "retained_earnings", "revenue_reserves", "revaluation_reserve",
    "total_equity", "equity_attributable_owners", "non_controlling_interest",
    "non_current_liabilities", "current_liabilities", "total_liabilities",
    "total_equity_and_liabilities", "long_term_borrowings", "short_term_borrowings",
    "current_portion_lt_debt", "lease_liabilities", "trade_payables",
    "deferred_tax_liability", "deposits", "bills_payable", "due_to_financial_institutions",
}

# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class ExtractedLineItem:
    concept_code: str
    raw_label: str
    reported_value: float
    page_number: int
    statement_type: str  # BS, PL, CF
    fiscal_year: int
    note_ref: Optional[str] = None
    is_comparative: bool = False
    bbox: Optional[List[float]] = None
    raw_value_text: Optional[str] = None
    proposed_value: Optional[float] = None
    correction_reason: Optional[str] = None
    verification_evidence: Optional[str] = None


@dataclass
class ExtractedStatement:
    ticker: str
    fiscal_year: int
    period_end_date: str
    period_type: str = "FY"
    is_cumulative_ytd: bool = False
    basis: str = "UNCONSOLIDATED"
    statement_type: str = "PL"
    currency: str = "PKR"
    reporting_scale: float = 1000.0
    reported_unit: str = "PKR_THOUSANDS"
    source_file: str = ""
    source_sha256: str = ""
    source_fiscal_year: Optional[int] = None
    extraction_method: str = "PYMUPDF_COORDS"
    is_comparative_column: bool = False
    line_items: List[ExtractedLineItem] = field(default_factory=list)
    validation_errors: List[str] = field(default_factory=list)
    validation_status: str = "REVIEW_REQUIRED"  # VERIFIED, REVIEW_REQUIRED, REJECTED
    confidence_score: float = 1.0
    audit_notes: Optional[str] = None
    page_numbers: List[int] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers: Unicode, Hashing, Scale, Numbers, Dates
# ---------------------------------------------------------------------------

def _nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "")


def scale_to_reported_unit(scale: float) -> str:
    if scale >= 999_999.0:
        return "PKR_MILLIONS"
    if scale >= 999.0:
        return "PKR_THOUSANDS"
    return "PKR"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


_SCALE_THOUSAND_RE = re.compile(
    r"(?:rs\.?|pkr|rupees?)?\s*(?:in\s+)?['\"‘’]?\s*(?:th[ao]usands?|'000'|‘000’|000s|\(000\)|‘000|\('000\)|000\)|'000)"
    r"|(?:rs\.?|pkr|rupees?)\s+in\s+000\b",
    re.IGNORECASE,
)
_SCALE_MILLION_HEADER_RE = re.compile(
    r"(?:rs\.?|pkr|rupees?)\s*(?:in\s+)?['\"‘’]?\s*millions?|\(?\s*rs\.?\s*in\s+mn\b",
    re.IGNORECASE,
)
_SCALE_EXACT_RE = re.compile(
    r"\(in\s+rupees\)|amount\s+in\s+rupees|\brupees\s+rupees\b|\(rupees\)|^-+\s*\(?rupees\)?\s*-+$",
    re.IGNORECASE,
)


def detect_scale(text: str) -> float:
    """
    Detect reporting multiplier from full-page text.
    Scans the entire normalized page (not just head/tail windows, since 2-up spreads
    and mid-page statement headers often place 'Rupees in 000' past offset 1600) and
    prioritizes explicit thousands over incidental 'Rupees' EPS sub-headers.
    """
    norm = _nfkc(text).replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    head = re.sub(r"\s+", " ", norm)

    if _SCALE_THOUSAND_RE.search(head):
        return 1_000.0
    if _SCALE_MILLION_HEADER_RE.search(head):
        return 1_000_000.0
    if _SCALE_EXACT_RE.search(head):
        return 1.0
    if re.search(r"\b(?:rupees|pkr)\b", head, re.IGNORECASE) and not _SCALE_THOUSAND_RE.search(head):
        return 1.0
    return 1_000.0


_DOT_COMMA_PATTERN_A = re.compile(r"^\(?\d{1,3}(?:,\d{3})*\.\d{3},\d{3}\)?$")  # e.g. 81,654.298,337
_DOT_COMMA_PATTERN_B = re.compile(r"^\(?\d{1,3}(?:,\d{3})+\.\d{3}\)?$")       # e.g. 23,604,642.851


def parse_number_with_audit(token: str) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    """
    Parse financial numeric tokens and detect PDF dot-for-comma typographic corruptions.
    Returns (raw_parsed_value, proposed_corrected_value, correction_reason).
    """
    if not token:
        return None, None, None
    tok = _nfkc(token).strip().replace(" ", "")
    if not tok or tok in {"-", "—", "–", "nil", "Nil", "NIL", "(", ")"}:
        return None, None, None

    proposed_val: Optional[float] = None
    reason: Optional[str] = None

    # Check typographic dot-for-comma patterns BEFORE stripping commas
    if _DOT_COMMA_PATTERN_A.fullmatch(tok) or _DOT_COMMA_PATTERN_B.fullmatch(tok):
        neg_t = tok.startswith("(") and tok.endswith(")")
        inner = tok[1:-1] if neg_t else tok
        digits_only = inner.replace(",", "").replace(".", "")
        if digits_only.isdigit():
            proposed_val = float(digits_only)
            if neg_t:
                proposed_val = -proposed_val
            reason = f"Dot-for-comma typo detected in '{tok}'; proposed integer {digits_only}"

    s = tok.replace(",", "")
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1]
    elif s.startswith("-"):
        neg = True
        s = s[1:]
    if not re.fullmatch(r"\d+(?:\.\d+)?", s):
        return None, None, None
    try:
        raw_val = float(s)
        raw_val = -raw_val if neg else raw_val
        return raw_val, proposed_val, reason
    except ValueError:
        return None, None, None


def parse_number(token: str) -> Optional[float]:
    """Parse financial numeric tokens including (1,234.56) negatives."""
    raw_val, _, _ = parse_number_with_audit(token)
    return raw_val


_MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_DATE_PATTERNS = [
    re.compile(r"(?:as\s+at|ended)\s+(?:the\s+)?(\d{1,2})\s+([a-z]+),?\s+(20\d{2})", re.IGNORECASE),
    re.compile(r"(?:as\s+at|ended)\s+([a-z]+)\s+(\d{1,2}),?\s+(20\d{2})", re.IGNORECASE),
    re.compile(r"(\d{1,2})\s+(june|december|march|september)\s+(20\d{2})", re.IGNORECASE),
    re.compile(r"(june|december|march|september)\s+(\d{1,2}),?\s+(20\d{2})", re.IGNORECASE),
]


def parse_period_end(text: str, fye_month_hint: int = 6) -> Optional[Tuple[int, str]]:
    head = re.sub(r"\s+", " ", _nfkc(text)[:1400])
    candidates: List[Tuple[int, str]] = []
    for idx, pat in enumerate(_DATE_PATTERNS):
        for m in pat.finditer(head):
            if idx in (0, 2):
                day = int(m.group(1))
                mon = _MONTH_MAP.get(m.group(2).lower(), fye_month_hint)
                yr = int(m.group(3))
            else:
                mon = _MONTH_MAP.get(m.group(1).lower(), fye_month_hint)
                day = int(m.group(2))
                yr = int(m.group(3))
            if 2015 <= yr <= 2030 and 1 <= mon <= 12 and 1 <= day <= 31:
                candidates.append((yr, f"{yr}-{mon:02d}-{day:02d}"))
    if not candidates:
        return None
    # Prefer the most recent reporting date (avoids picking comparative audited FYE over interim end)
    candidates.sort(key=lambda x: x[1], reverse=True)
    return candidates[0]


def extract_period_end_from_filename(filename: str) -> Optional[str]:
    """Extract YYYY-MM-DD period-end date from PSX quarterly/interim filenames when explicitly encoded."""
    fn = filename.replace("Marach", "March").replace("marach", "march")
    m_iso = re.search(r"(20[12]\d)[-_](\d{2})[-_](\d{2})", fn)
    if m_iso:
        yr, mo, dy = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"{yr}-{mo:02d}-{dy:02d}"
    m_dmy = re.search(r"(?<!\d)(\d{2})[-_](\d{2})[-_](20[12]\d)(?!\d)", fn)
    if m_dmy:
        dy, mo, yr = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"{yr}-{mo:02d}-{dy:02d}"
    m_mdy = re.search(
        r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)[-_,\s]+(\d{1,2})(?:st|nd|rd|th)?[-_,\s]+(20[12]\d)",
        fn,
        re.IGNORECASE,
    )
    if m_mdy:
        mo = _MONTH_MAP.get(m_mdy.group(1).lower(), 0)
        dy, yr = int(m_mdy.group(2)), int(m_mdy.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"{yr}-{mo:02d}-{dy:02d}"
    m_dmy_txt = re.search(
        r"(\d{1,2})(?:st|nd|rd|th)?[-_,\s]+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)[-_,\s]+(20[12]\d)",
        fn,
        re.IGNORECASE,
    )
    if m_dmy_txt:
        dy = int(m_dmy_txt.group(1))
        mo = _MONTH_MAP.get(m_dmy_txt.group(2).lower(), 0)
        yr = int(m_dmy_txt.group(3))
        if 1 <= mo <= 12 and 1 <= dy <= 31:
            return f"{yr}-{mo:02d}-{dy:02d}"
    return None


def extract_fy_from_filename(filename: str) -> Optional[int]:
    m = re.search(r"(?:FY|_|-)(\d{4})", filename, re.IGNORECASE)
    if m:
        return int(m.group(1))
    m2 = re.search(r"(20\d{2})", filename)
    return int(m2.group(1)) if m2 else None


def _is_garbled_text(text: str) -> bool:
    """Detect broken PDF font CMap encodings (e.g. '/RQJ terP', '6KDre', 'GHEts')."""
    if not text or len(text.strip()) < 60:
        return False
    tokens = re.findall(r"\S+", text)
    if len(tokens) < 15:
        return False
    garbled = 0
    for tok in tokens[:250]:
        if re.search(r"[A-Za-z][\\|][A-Za-z]|[a-z][A-Z]{2,}[a-z]|\d[A-Z][a-z]{2,}", tok):
            garbled += 1
        elif tok.startswith("/") and len(tok) >= 4 and re.search(r"[A-Z]{2,}", tok):
            garbled += 1
    return (garbled / min(len(tokens), 250)) > 0.04


# ---------------------------------------------------------------------------
# Visual Row Clustering & Header Detection
# ---------------------------------------------------------------------------

def cluster_words_into_rows(
    page: fitz.Page,
    y_tol: float = 3.5,
    clip: Optional[fitz.Rect] = None,
) -> List[List[Tuple[float, float, float, float, str]]]:
    """Extract words via PyMuPDF and cluster into visual horizontal rows sorted top-to-bottom, left-to-right."""
    raw_words = page.get_text("words", clip=clip) if clip is not None else page.get_text("words")
    if not raw_words:
        return []
    sorted_words = sorted(raw_words, key=lambda w: (w[1], w[0]))
    rows: List[List[Tuple[float, float, float, float, str]]] = []
    cur_row: List[Tuple[float, float, float, float, str]] = []
    cur_y: Optional[float] = None

    for w in sorted_words:
        x0, y0, x1, y1 = float(w[0]), float(w[1]), float(w[2]), float(w[3])
        text = _nfkc(str(w[4]))
        if not text:
            continue
        if cur_y is None or abs(y0 - cur_y) <= y_tol:
            cur_row.append((x0, y0, x1, y1, text))
            if cur_y is None:
                cur_y = y0
        else:
            rows.append(sorted(cur_row, key=lambda item: item[0]))
            cur_row = [(x0, y0, x1, y1, text)]
            cur_y = y0
    if cur_row:
        rows.append(sorted(cur_row, key=lambda item: item[0]))
    return rows


def detect_statement_header(visual_top_text: str, full_page_text: Optional[str] = None) -> Tuple[Optional[str], str]:
    """
    Determine whether a page (or half-spread) is a primary financial statement (BS, PL, CF)
    and its consolidation basis (CONSOLIDATED / UNCONSOLIDATED).
    """
    tl = re.sub(r"\s+", " ", _nfkc(visual_top_text)).lower()

    exclusions = [
        "notes to the", "note to the", "notes to and forming", "independent auditor",
        "auditors' report", "auditor's report", "horizontal analysis", "vertical analysis",
        "six years", "ten years", "key financial", "financial highlights", "at a glance",
        "statement of value added", "pattern of shareholding", "table of contents",
        "directors' report", "chairperson", "chairman's review",
        "quarterly analysis", "ratio analysis", "dupont", "graphical",
        "analysis of statement", "profit and loss summary", "summary of statement",
        "financial summary", "balance sheet summary", "statement of changes in equity",
    ]
    # Guard against decorative sidebar navigation tabs mentioning "Independent Auditor's Report"
    # or "Statement of Changes in Equity" on actual primary statement pages (e.g. MARI FY2026)
    fl_check = re.sub(r"\s+", " ", _nfkc(full_page_text)).lower() if full_page_text else tl
    has_primary_stmt_date_title = bool(
        re.search(
            r"(?:statement of financial position\s+as\s+at|statement of profit or loss\s+(?:and\s+other\s+comprehensive\s+income\s+)?for\s+the\s+(?:year|period|three|six|nine)|statement of cash flows\s+for\s+the\s+(?:year|period|three|six|nine))",
            tl,
        )
    )
    is_actual_audit_opinion = any(
        k in fl_check for k in ("we have audited", "basis for opinion", "key audit matters", "responsibilities of management")
    )
    sidebar_safe = {"independent auditor", "auditors' report", "auditor's report", "statement of changes in equity"}
    effective_exclusions = [
        ex for ex in exclusions
        if not (has_primary_stmt_date_title and not is_actual_audit_opinion and ex in sidebar_safe)
    ]
    if any(ex in tl for ex in effective_exclusions):
        return None, "UNCONSOLIDATED"

    if "unconsolidated" in tl or "separate financial" in tl or "standalone" in tl:
        basis = "UNCONSOLIDATED"
    elif "consolidated" in tl:
        basis = "CONSOLIDATED"
    else:
        basis = "UNCONSOLIDATED"

    if any(k in tl for k in ["statement of financial position", "balance sheet"]):
        return "BS", basis
    if any(k in tl for k in ["statement of profit or loss", "profit and loss account", "income statement", "statement of income"]):
        if "other comprehensive income" in tl and "profit or loss" not in tl and "profit and loss" not in tl:
            return None, basis
        return "PL", basis
    if any(k in tl for k in ["statement of cash flows", "cash flow statement"]):
        return "CF", basis

    # Fallback on full-page text when statement banner renders at the bottom of the PDF stream (e.g. PSO)
    if full_page_text:
        fl = re.sub(r"\s+", " ", _nfkc(full_page_text)).lower()
        if any(ex in fl for ex in exclusions):
            return None, "UNCONSOLIDATED"
        if re.match(r"^\s*\d{1,2}\s+[A-Z\s]{5,}\b", _nfkc(full_page_text).strip()):
            return None, "UNCONSOLIDATED"
        if "unconsolidated" in fl or "separate financial" in fl:
            basis = "UNCONSOLIDATED"
        elif "consolidated" in fl:
            basis = "CONSOLIDATED"
        if any(k in fl for k in ["statement of financial position", "balance sheet"]) and ("total assets" in fl or "non-current assets" in fl or "equity and liabilities" in fl):
            return "BS", basis
        if any(k in fl for k in ["statement of profit or loss", "profit and loss account", "income statement"]) and ("gross profit" in fl or "cost of sales" in fl or "cost of products sold" in fl or "profit / return earned" in fl or "mark-up" in fl):
            return "PL", basis
        if any(k in fl for k in ["statement of cash flows", "cash flow statement"]) and "operating activities" in fl:
            return "CF", basis

    return None, basis


def _detect_structural_statement(
    rows: List[List[Tuple[float, float, float, float, str]]],
    full_text: str,
    inherited_basis: str = "UNCONSOLIDATED",
    max_cols: int = 3,
) -> Tuple[Optional[str], str]:
    """Structural anchor detection for pages with graphic/vector-outlined banners (e.g. HCAR)."""
    fl = re.sub(r"\s+", " ", _nfkc(full_text)).lower()
    if any(ex in fl for ex in [
        "notes to the", "notes to and forming", "independent auditor", "auditors' report",
        "horizontal analysis", "vertical analysis", "financial highlights", "statement of changes in equity",
        "six years", "ten years", "dupont", "table of contents", "balance as on", "balance as at",
    ]):
        return None, inherited_basis
    if "other comprehensive income" in fl[:400] and "cost of sales" not in fl and "gross profit" not in fl:
        return None, inherited_basis
    # Strict primary-statement column guard: 2..max_cols columns only (rejects 6-year / 10-year highlight tables)
    ycols = _find_year_columns(rows, max_cols=max_cols)
    if len(ycols) < 2 or len(ycols) > max_cols:
        return None, inherited_basis

    basis = inherited_basis
    if "unconsolidated" in fl or "separate financial" in fl:
        basis = "UNCONSOLIDATED"
    elif "consolidated" in fl:
        basis = "CONSOLIDATED"

    if ("equity and liabilities" in fl or "non-current assets" in fl or "non current assets" in fl) and ("property, plant and equipment" in fl or "share capital" in fl):
        return "BS", basis
    if ("cost of sales" in fl or "cost of products sold" in fl) and "gross profit" in fl and ("profit before" in fl or "earnings per share" in fl):
        return "PL", basis
    if ("cash flows from operating activities" in fl or "cash flow from operating activities" in fl) and "investing activities" in fl:
        return "CF", basis
    return None, basis


def _map_label(label: str, stmt_type: str, bs_section: Optional[str] = None, allow_header: bool = False) -> Optional[str]:
    norm = re.sub(r"\s+", " ", _nfkc(label).lower()).strip()
    norm = re.sub(r"^\d+(?:\.\d+)*\s+", "", norm)
    norm = norm.strip(" .:-")
    if not norm or len(norm) < 3:
        return None

    # Guard PL pre-tax rows against colliding with tax or levy lines
    block_tax_codes = False
    if stmt_type == "PL" and "before" in norm and ("tax" in norm or "levy" in norm or "levies" in norm):
        block_tax_codes = True

    if stmt_type == "PL":
        table = PL_EXACT_AND_PRIORITY
    elif stmt_type == "BS":
        table = BS_EXACT_AND_PRIORITY
    else:
        table = CF_EXACT_AND_PRIORITY

    if stmt_type == "CF":
        norm_cf = re.sub(r"\s*/\s*", " / ", norm)
        norm_cf = (
            norm_cf.replace("utilised", "used")
            .replace("utilized", "used")
            .replace("nvesting", "investing")
            .replace("cashflows", "cash flows")
        )
        if "continued operations" not in norm_cf and "discontinued operations" not in norm_cf:
            if re.search(r"\bnet\s+cash\b.*\boperating\s+activit", norm_cf) or re.match(
                r"^cash\s+(?:generated\s+from|used\s+in|inflows?\s+from|outflows?\s+from|flows?\s+from)\s+operating\s+activit",
                norm_cf,
            ):
                return "net_cash_cfo"
            if re.search(r"\bnet\s+cash\b.*\binvesting\s+activit", norm_cf):
                return "net_cash_cfi"
            if re.search(r"\bnet\s+cash\b.*\bfinancing\s+activit", norm_cf):
                return "net_cash_cff"
        norm = norm_cf

    def _allowed(code: Optional[str]) -> bool:
        if code is None:
            return True
        if code.endswith("_header") and not allow_header:
            return True  # caller decides whether to ignore _header
        if block_tax_codes and code in ("income_tax", "taxation", "levy_final_tax"):
            return False
        if stmt_type == "PL" and code == "levy_final_tax":
            if any(bad in norm for bad in ("trade discount", "sales tax", "excise", "price differential", "duties", "rebate", "commission", "petroleum development")):
                return False
        if stmt_type == "PL" and code == "share_of_profit_associates":
            if "other comprehensive" in norm or "reclassified" in norm:
                return False
        if stmt_type == "PL" and code == "profit_after_tax":
            if any(bad in norm for bad in ("share of", "equity method", "associate", "joint venture", "other comprehensive")):
                return False
        if stmt_type == "CF" and code == "depreciation_amortisation":
            if any(
                bad in norm
                for bad in (
                    "capitalised", "capitalized", "government grant", "deferred grant", "deferred income",
                    "deferred credit", "deferred revenue", "rate of", "%", "useful li",
                    "policy", "pakistani rupee", "exchange", "loan", "lease liability",
                    "unwinding", "discount", "amortized cost", "amortised cost",
                    "earning before", "earnings before", "ebitda",
                )
            ):
                return False
        if stmt_type == "CF" and code in ("net_cash_cfo", "net_cash_cfi", "net_cash_cff"):
            if "continued operations" in norm or "discontinued operations" in norm:
                return False
        if stmt_type == "BS" and bs_section:
            if bs_section in ("EQUITY", "NON_CURRENT_LIABILITIES", "CURRENT_LIABILITIES") and code in _BS_ASSET_CONCEPTS:
                return False
            if bs_section in ("NON_CURRENT_ASSETS", "CURRENT_ASSETS") and code in _BS_EQUITY_LIAB_CONCEPTS:
                return False
        return True

    for frag, code in table:
        if norm == frag and _allowed(code):
            return code
    for frag, code in table:
        if frag in norm and _allowed(code):
            return code
    return None


_SHORT_DATE_COL_RE = re.compile(
    r"^(?:\d{1,2})[-/](jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[-/](\d{2,4})$",
    re.IGNORECASE,
)


def _find_ordered_year_columns(
    rows: List[List[Tuple[float, float, float, float, str]]],
    max_rows: int = 20,
) -> List[Tuple[int, float]]:
    """Locate ordered (fiscal_year, x_mid) column headers, preserving duplicate-year slots on Q1 BS."""
    for r in rows[:max_rows]:
        found: List[Tuple[int, float]] = []
        for x0, y0, x1, y1, txt in r:
            clean = _nfkc(txt).strip("(),.:")
            if re.fullmatch(r"20(?:1[89]|2[0-7])", clean):
                found.append((int(clean), (x0 + x1) / 2.0))
            else:
                m_sd = _SHORT_DATE_COL_RE.match(clean)
                if m_sd:
                    yy = int(m_sd.group(2))
                    yr = (2000 + yy) if yy < 100 else yy
                    if 2018 <= yr <= 2027:
                        found.append((yr, (x0 + x1) / 2.0))
        if len(found) >= 2:
            return sorted(found, key=lambda it: it[1])
    return []


def _find_year_columns(
    rows: List[List[Tuple[float, float, float, float, str]]],
    max_cols: int = 3,
) -> Dict[int, float]:
    """Locate x-centers for distinct fiscal year columns from top rows."""
    ordered = _find_ordered_year_columns(rows)
    year_cols: Dict[int, float] = {}
    if not ordered:
        return year_cols
    # When max_cols <= 3 (annual mode), preserve unique years; if 4-col interim PL appears with allow max_cols=4, caller uses _select_quarterly_ytd_columns
    for yr, x_mid in ordered:
        if yr not in year_cols:
            year_cols[yr] = x_mid
    if len(ordered) > len(year_cols) and max_cols >= 4:
        # Represent multi-column duplicate years using sentinel keys only for length check via _find_ordered_year_columns
        return {idx: x_mid for idx, (_, x_mid) in enumerate(ordered[:max_cols])}
    return year_cols


def compute_fiscal_period_info(
    period_end_date: str,
    fye_month_hint: int = 6,
    is_interim: bool = False,
) -> Tuple[int, str, bool]:
    """Map an ISO period_end_date to (fiscal_year, period_type, is_cumulative_ytd)."""
    m_dt = re.match(r"(20\d{2})-(\d{2})-(\d{2})", period_end_date or "")
    if not m_dt:
        return 2026, ("Q1" if is_interim else "FY"), is_interim
    end_yr, end_mon = int(m_dt.group(1)), int(m_dt.group(2))
    fye = fye_month_hint or 6
    fy = end_yr if end_mon <= fye else end_yr + 1
    if not is_interim:
        return fy, "FY", False
    months_in_fy = ((end_mon - fye - 1) % 12) + 1
    if months_in_fy <= 3:
        return fy, "Q1", True
    if months_in_fy <= 6:
        return fy, "H1", True
    if months_in_fy <= 9:
        return fy, "9M", True
    return fy, "Q4", True


def _select_quarterly_columns(
    rows: List[List[Tuple[float, float, float, float, str]]],
    stmt_type: str,
    cur_fy: int,
    pri_fy: int,
) -> Tuple[Dict[str, float], Dict[str, int], float, bool]:
    """
    Disambiguate 2-column vs 4-column PSX quarterly tables (Three Months vs Cumulative Six/Nine Months).
    Returns (slot_x_map {'CUR': x, 'PRI': x}, slot_fy_map {'CUR': fy, 'PRI': fy}, first_num_col_x, is_cumulative_ytd).
    """
    ordered = _find_ordered_year_columns(rows, max_rows=22)
    if not ordered:
        return {}, {"CUR": cur_fy, "PRI": pri_fy}, 300.0, True

    first_num_col_x = min(x for _, x in ordered) - 35.0
    if len(ordered) >= 4 and stmt_type in ("PL", "CF"):
        # Inspect header rows to locate YTD ("nine"/"six"/"half"/"cumulative") vs standalone ("three"/"quarter")
        x_ytd: List[float] = []
        x_3m: List[float] = []
        for r in rows[:16]:
            for x0, _, x1, _, txt in r:
                tl = _nfkc(txt).lower()
                xm = (x0 + x1) / 2.0
                if xm < first_num_col_x - 30.0:
                    continue
                if any(k in tl for k in ("nine", "six", "half", "cumul")):
                    x_ytd.append(xm)
                elif any(k in tl for k in ("three", "quarter")):
                    x_3m.append(xm)
        if x_ytd and x_3m:
            pick_right = (sum(x_ytd) / len(x_ytd)) > (sum(x_3m) / len(x_3m))
        elif x_ytd:
            avg_ytd = sum(x_ytd) / len(x_ytd)
            mid_x = (ordered[0][1] + ordered[-1][1]) / 2.0
            pick_right = avg_ytd >= mid_x
        else:
            # PSX standard order is [Three Months (2 cols), Six/Nine Months YTD (2 cols)] on the right
            pick_right = True
        pair = ordered[-2:] if pick_right else ordered[:2]
        slot_x = {"CUR": pair[0][1], "PRI": pair[1][1]}
        slot_fy = {"CUR": cur_fy, "PRI": pri_fy}
        return slot_x, slot_fy, first_num_col_x, True

    # 2-column table (e.g. BS, CF, or Q1 PL)
    pair = ordered[:2]
    slot_x = {"CUR": pair[0][1], "PRI": pair[1][1]}
    slot_fy = {"CUR": cur_fy, "PRI": pri_fy}
    # Guard against an H1/9M PL showing only standalone Three Months without Six/Nine Months
    header_blob = " ".join(" ".join(w[4].lower() for w in r) for r in rows[:16])
    is_cum = True
    if stmt_type in ("PL", "CF") and ("three month" in header_blob or "three-month" in header_blob or "quarter ended" in header_blob):
        if not any(k in header_blob for k in ("six month", "six-month", "nine month", "nine-month", "half year")):
            # Q1 standalone 3M IS cumulative YTD; only mark False if title indicates H1/9M Q-only
            if "six" in header_blob or "nine" in header_blob or "second quarter" in header_blob or "third quarter" in header_blob:
                is_cum = False
    return slot_x, slot_fy, first_num_col_x, is_cum


def _split_row_label_and_numbers(
    row: List[List[Tuple[float, float, float, float, str]]] | List[Tuple[float, float, float, float, str]],
    year_cols: Dict[Any, float],
    default_current_yr: Any,
    first_num_col_x: Optional[float] = None,
    col_tol: float = 65.0,
) -> Tuple[str, Dict[Any, Tuple[float, str, Optional[float], Optional[str]]], Optional[str], List[float]]:
    """
    Separate a visual row into:
    - text label on the left
    - numeric values mapped by column key (fiscal year int or 'CUR'/'PRI' slot)
    - optional note reference
    - bounding box [x0, y0, x1, y1]
    """
    if not row:
        return "", {}, None, [0.0, 0.0, 0.0, 0.0]

    bbox = [
        round(min(w[0] for w in row), 1),
        round(min(w[1] for w in row), 1),
        round(max(w[2] for w in row), 1),
        round(max(w[3] for w in row), 1),
    ]

    min_yr_x = first_num_col_x if first_num_col_x is not None else (min(year_cols.values()) - 45.0 if year_cols else 300.0)
    label_tokens: List[str] = []
    num_tokens: List[Tuple[float, float, str, Optional[float], Optional[str]]] = []
    note_ref: Optional[str] = None

    for x0, y0, x1, y1, txt in row:
        x_mid = (x0 + x1) / 2.0
        raw_val, prop_val, reason = parse_number_with_audit(txt)
        if raw_val is not None and x_mid >= min_yr_x:
            num_tokens.append((x_mid, raw_val, txt, prop_val, reason))
        elif re.fullmatch(r"\d{1,2}(?:\.\d{1,2})?", txt) and not num_tokens and x_mid < min_yr_x and x_mid >= 165.0:
            note_ref = txt
        elif raw_val is not None and not year_cols and x0 > 240.0:
            num_tokens.append((x_mid, raw_val, txt, prop_val, reason))
        else:
            if txt.strip() in {"-", "—", "–"} and x_mid >= min_yr_x:
                continue
            label_tokens.append(txt)

    label = " ".join(label_tokens).strip()
    values_by_year: Dict[Any, Tuple[float, str, Optional[float], Optional[str]]] = {}

    if num_tokens:
        if len(year_cols) >= 2:
            sorted_ycols = sorted(year_cols.items(), key=lambda kv: kv[1])
            best_dist: Dict[Any, float] = {}
            for x_mid, raw_val, raw_txt, prop_val, reason in num_tokens:
                closest_yr, closest_x = min(sorted_ycols, key=lambda kv: abs(kv[1] - x_mid))
                dist = abs(closest_x - x_mid)
                if dist <= col_tol and (closest_yr not in best_dist or dist < best_dist[closest_yr]):
                    best_dist[closest_yr] = dist
                    values_by_year[closest_yr] = (raw_val, raw_txt, prop_val, reason)
        else:
            pri_key = "PRI" if default_current_yr == "CUR" else (default_current_yr - 1)
            if len(num_tokens) >= 2:
                values_by_year[default_current_yr] = (num_tokens[-2][1], num_tokens[-2][2], num_tokens[-2][3], num_tokens[-2][4])
                values_by_year[pri_key] = (num_tokens[-1][1], num_tokens[-1][2], num_tokens[-1][3], num_tokens[-1][4])
            elif len(num_tokens) == 1:
                values_by_year[default_current_yr] = (num_tokens[0][1], num_tokens[0][2], num_tokens[0][3], num_tokens[0][4])

    return label, values_by_year, note_ref, bbox


def extract_statement_pages_from_rows(
    pages_rows: List[Tuple[int, List[List[Tuple[float, float, float, float, str]]]]],
    stmt_type: str,
    basis: str,
    default_current_yr: int,
    period_end_date: str,
    reporting_scale: float,
    source_file: str,
    source_sha256: str,
    ticker: str,
    extraction_method: str,
    sector_code: str = "",
    source_fiscal_year: Optional[int] = None,
    is_interim: bool = False,
    fye_month_hint: int = 6,
) -> List[ExtractedStatement]:
    """Parse current-year and prior-year comparative statements (Annual or Quarterly YTD) with audit proof."""
    all_rows_with_page: List[Tuple[int, List[Tuple[float, float, float, float, str]], Optional[Dict[Any, float]], Optional[float], float]] = []

    if is_interim:
        cur_fy, interim_ptype, _ = compute_fiscal_period_info(period_end_date, fye_month_hint, is_interim=True)
        pri_fy = cur_fy - 1
        year_cols: Dict[Any, float] = {}
        global_first_num_x: Optional[float] = None
        global_tol = 65.0
        for pg_num, rows in pages_rows:
            ordered = _find_ordered_year_columns(rows, max_rows=22)
            slot_x, _, first_x, _ = _select_quarterly_columns(rows, stmt_type, cur_fy, pri_fy)
            pg_tol = 65.0
            if len(ordered) >= 4:
                xs_sorted = sorted(x for _, x in ordered)
                gaps = [xs_sorted[k + 1] - xs_sorted[k] for k in range(len(xs_sorted) - 1) if xs_sorted[k + 1] - xs_sorted[k] > 5.0]
                if gaps:
                    pg_tol = max(24.0, min(38.0, min(gaps) * 0.50))
                else:
                    pg_tol = 32.0
            if not year_cols and slot_x:
                year_cols = slot_x
                global_first_num_x = first_x
                global_tol = pg_tol
            for r in rows:
                all_rows_with_page.append((pg_num, r, slot_x or None, first_x if slot_x else global_first_num_x, pg_tol if slot_x else global_tol))
        slot_keys = ("CUR", "PRI")
        slot_meta = {
            "CUR": {
                "yr": cur_fy,
                "ptype": interim_ptype,
                "is_cum": stmt_type in ("PL", "CF"),
                "is_comp": False,
                "ped": period_end_date,
            },
            "PRI": {
                "yr": pri_fy,
                "ptype": "FY" if stmt_type == "BS" else interim_ptype,
                "is_cum": False if stmt_type == "BS" else True,
                "is_comp": True,
                "ped": (
                    f"{pri_fy}-{fye_month_hint:02d}-{calendar.monthrange(pri_fy, fye_month_hint)[1]:02d}"
                    if stmt_type == "BS"
                    else period_end_date
                ),
            },
        }
        # Re-check whether a 2-column PL inside an H1/9M PDF only showed standalone 3-month numbers
        if stmt_type in ("PL", "CF"):
            any_cum = True
            for _, rows in pages_rows:
                _, _, _, page_cum = _select_quarterly_columns(rows, stmt_type, cur_fy, pri_fy)
                if not page_cum:
                    any_cum = False
            slot_meta["CUR"]["is_cum"] = any_cum
            slot_meta["PRI"]["is_cum"] = any_cum
        default_key: Any = "CUR"
    else:
        year_cols = {}
        for pg_num, rows in pages_rows:
            pg_ycols = _find_year_columns(rows)
            if not year_cols and pg_ycols:
                year_cols = pg_ycols
            for r in rows:
                all_rows_with_page.append((pg_num, r, pg_ycols or None, None, 65.0))

        if year_cols:
            sorted_yrs = sorted(year_cols.keys(), reverse=True)
            cur_yr = sorted_yrs[0]
            pri_yr = sorted_yrs[1] if len(sorted_yrs) > 1 else cur_yr - 1
        else:
            cur_yr = default_current_yr
            pri_yr = default_current_yr - 1
        slot_keys = (cur_yr, pri_yr)
        slot_meta = {
            cur_yr: {"yr": cur_yr, "ptype": "FY", "is_cum": False, "is_comp": False, "ped": period_end_date},
            pri_yr: {"yr": pri_yr, "ptype": "FY", "is_cum": False, "is_comp": True, "ped": period_end_date},
        }
        default_key = cur_yr

    items_by_year: Dict[Any, List[ExtractedLineItem]] = {k: [] for k in slot_keys}
    seen_by_year: Dict[Any, set[str]] = {k: set() for k in slot_keys}

    # Buffers for label-less BS/PL subtotals & multi-line CF depreciation/amortisation summing
    equity_subtotals: Dict[Any, List[Tuple[int, float, str, Optional[float], Optional[str], List[float]]]] = {k: [] for k in slot_keys}
    liab_subtotals: Dict[Any, List[Tuple[int, float, str, Optional[float], Optional[str], List[float]]]] = {k: [] for k in slot_keys}
    pl_pre_cos_subtotals: Dict[Any, List[Tuple[int, float, str, Optional[float], Optional[str], List[float]]]] = {k: [] for k in slot_keys}
    cf_da_candidates: Dict[Any, List[Tuple[bool, ExtractedLineItem]]] = {k: [] for k in slot_keys}
    cf_past_cfo_adjustments: bool = False

    bs_section: Optional[str] = None
    in_authorized_capital: bool = False
    last_mapped_code: Optional[str] = None
    pl_opex_sum_cur: float = 0.0
    last_pl_label_was_opex: bool = False
    prev_unnumbered_label: str = ""

    for pg_num, row, pg_ycols, pg_first_x, pg_tol in all_rows_with_page:
        active_ycols = pg_ycols if (pg_ycols and len(pg_ycols) >= 2) else year_cols
        label, vals_by_yr, note_ref, bbox = _split_row_label_and_numbers(
            row, active_ycols, default_key, first_num_col_x=pg_first_x, col_tol=pg_tol
        )
        label_lower = label.lower()
        norm_hdr = re.sub(r"\s*[-–—]\s*", "-", label_lower).strip()

        if stmt_type == "BS":
            if "authorized share capital" in norm_hdr or "authorised share capital" in norm_hdr or "authorized capital" in norm_hdr or "authorised capital" in norm_hdr:
                in_authorized_capital = True
            elif any(k in norm_hdr for k in ("issued ordinary", "issued, subscribed", "issued share capital", "paid-up", "paid up", "capital reserve", "revenue reserve", "unappropriated", "shareholders' equity")):
                in_authorized_capital = False

            # Update section header ONLY on pure header lines (no numbers) and never on "current portion of non-current..."
            if not vals_by_yr and "current portion" not in norm_hdr and "current maturity" not in norm_hdr:
                if "non-current assets" in norm_hdr:
                    bs_section = "NON_CURRENT_ASSETS"
                    in_authorized_capital = False
                elif "current assets" in norm_hdr and "non" not in norm_hdr:
                    bs_section = "CURRENT_ASSETS"
                elif norm_hdr in ("equity", "equity and reserves", "capital and reserves", "equity and liabilities") or "share capital and reserves" in norm_hdr or "shareholders' equity" in norm_hdr or "equity attributable" in norm_hdr:
                    bs_section = "EQUITY"
                elif "non-current liabilities" in norm_hdr:
                    bs_section = "NON_CURRENT_LIABILITIES"
                    in_authorized_capital = False
                elif "current liabilities" in norm_hdr and "non" not in norm_hdr:
                    bs_section = "CURRENT_LIABILITIES"
                    in_authorized_capital = False
                elif norm_hdr == "assets":
                    bs_section = "NON_CURRENT_ASSETS"
                    in_authorized_capital = False
            elif any(k in norm_hdr for k in ("share capital and reserves", "equity attributable")) or ("share capital" in norm_hdr and "authorized" not in norm_hdr and "authorised" not in norm_hdr):
                if bs_section is None:
                    bs_section = "EQUITY"

        if not vals_by_yr:
            if (
                label
                and len(label) <= 120
                and norm_hdr not in (
                    "assets", "non-current assets", "current assets", "equity",
                    "equity and liabilities", "share capital and reserves",
                    "shareholders' equity", "non-current liabilities", "current liabilities",
                    "other income", "other expenses", "operating activities",
                    "investing activities", "financing activities",
                )
            ):
                prev_unnumbered_label = label
            else:
                prev_unnumbered_label = ""
            continue

        if stmt_type == "BS" and in_authorized_capital and not any(k in norm_hdr for k in ("issued ordinary", "issued, subscribed", "paid-up", "paid up")):
            # Do not mistake Authorised Share Capital or its label-less subtotal for Paid-Up Capital / Total Equity
            prev_unnumbered_label = ""
            continue

        concept = _map_label(label, stmt_type, bs_section=bs_section) if label else None
        if concept is None and label and prev_unnumbered_label:
            combined_label = f"{prev_unnumbered_label} {label}".strip()
            combined_concept = _map_label(combined_label, stmt_type, bs_section=bs_section)
            if combined_concept:
                concept = combined_concept
                label = combined_label
                label_lower = label.lower()
                norm_hdr = re.sub(r"\s*[-–—]\s*", "-", label_lower).strip()
        prev_unnumbered_label = ""

        # Promote BS headers to total concepts ONLY when the header row itself contains numeric values (e.g. SAZEW)
        if stmt_type == "BS" and concept and concept.endswith("_header"):
            hdr_map = {
                "total_equity_header": "total_equity",
                "non_current_assets_header": "non_current_assets",
                "current_assets_header": "current_assets",
                "non_current_liabilities_header": "non_current_liabilities",
                "current_liabilities_header": "current_liabilities",
            }
            if concept == "total_equity_header" and ("shareholders" in label_lower or "total" in label_lower):
                concept = hdr_map.get(concept)
            else:
                concept = None

        # Handle label-less rows
        if stmt_type == "BS" and not concept and not label:
            if bs_section == "NON_CURRENT_ASSETS" and "non_current_assets" not in seen_by_year[default_key]:
                concept = "non_current_assets"
                label = "Total Non-Current Assets (Subtotal)"
            elif bs_section == "CURRENT_ASSETS":
                if "current_assets" not in seen_by_year[default_key]:
                    concept = "current_assets"
                    label = "Total Current Assets (Subtotal)"
                elif "total_assets" not in seen_by_year[default_key]:
                    nca_it = next((i for i in items_by_year[default_key] if i.concept_code == "non_current_assets"), None)
                    ca_it = next((i for i in items_by_year[default_key] if i.concept_code == "current_assets"), None)
                    cand_rv = vals_by_yr.get(default_key, (None,))[0]
                    if cand_rv is not None:
                        nca_ca_match = bool(
                            nca_it
                            and ca_it
                            and abs((nca_it.reported_value + ca_it.reported_value) - cand_rv) <= max(10.0, abs(cand_rv) * 0.005)
                        )
                        eq_liab_match = False
                        if not nca_ca_match and ca_it and cand_rv > ca_it.reported_value:
                            te_it = next((i for i in items_by_year[default_key] if i.concept_code == "total_equity"), None)
                            tl_it = next((i for i in items_by_year[default_key] if i.concept_code == "total_liabilities"), None)
                            tel_it = next((i for i in items_by_year[default_key] if i.concept_code == "total_equity_and_liabilities"), None)
                            te_est = te_it.reported_value if te_it else (max((c[1] for c in equity_subtotals[default_key]), default=None))
                            if tl_it:
                                tl_est = tl_it.reported_value
                            else:
                                ncl_i = next((i for i in items_by_year[default_key] if i.concept_code == "non_current_liabilities"), None)
                                cl_i = next((i for i in items_by_year[default_key] if i.concept_code == "current_liabilities"), None)
                                tl_est = (ncl_i.reported_value + cl_i.reported_value) if (ncl_i and cl_i) else None
                            if te_est is not None and tl_est is not None and abs((te_est + tl_est) - cand_rv) <= max(10.0, abs(cand_rv) * 0.005):
                                eq_liab_match = True
                            elif tel_it is not None and abs(tel_it.reported_value - cand_rv) <= max(10.0, abs(cand_rv) * 0.005):
                                eq_liab_match = True
                            elif any(abs(c[1] - cand_rv) <= max(10.0, abs(cand_rv) * 0.005) for c in liab_subtotals[default_key]):
                                eq_liab_match = True
                        if nca_ca_match or eq_liab_match:
                            concept = "total_assets"
                            label = "Total Assets (Subtotal)"
            elif bs_section == "EQUITY" and not in_authorized_capital:
                for sk, (rv, rt, pv, rsn) in vals_by_yr.items():
                    if sk in equity_subtotals:
                        equity_subtotals[sk].append((pg_num, rv, rt, pv, rsn, bbox))
                continue
            elif bs_section == "NON_CURRENT_LIABILITIES" and "non_current_liabilities" not in seen_by_year[default_key]:
                concept = "non_current_liabilities"
                label = "Total Non-Current Liabilities (Subtotal)"
            elif bs_section == "CURRENT_LIABILITIES":
                if "current_liabilities" not in seen_by_year[default_key]:
                    concept = "current_liabilities"
                    label = "Total Current Liabilities (Subtotal)"
                else:
                    for sk, (rv, rt, pv, rsn) in vals_by_yr.items():
                        if sk in liab_subtotals:
                            liab_subtotals[sk].append((pg_num, rv, rt, pv, rsn, bbox))
                    continue

        # Capture label-less PL subtotal rows between Revenue and Cost of Sales (e.g. LUCK FY2023 Net Revenue)
        if (
            stmt_type == "PL"
            and not concept
            and not label
            and "turnover_net" in seen_by_year[default_key]
            and "cost_of_sales" not in seen_by_year[default_key]
        ):
            for sk, (rv, rt, pv, rsn) in vals_by_yr.items():
                if sk in pl_pre_cos_subtotals:
                    pl_pre_cos_subtotals[sk].append((pg_num, rv, rt, pv, rsn, bbox))
            continue

        # Handle label-less PL Operating Profit subtotal immediately after opex (e.g. FFC p. 430)
        if stmt_type == "PL" and not concept and not label and last_pl_label_was_opex and "operating_profit_ebit" not in seen_by_year[default_key]:
            gp_it = next((i for i in items_by_year[default_key] if i.concept_code == "gross_profit"), None)
            cand_rv = vals_by_yr.get(default_key, (None,))[0]
            if gp_it and cand_rv is not None and abs((gp_it.reported_value - pl_opex_sum_cur) - cand_rv) <= max(10.0, abs(gp_it.reported_value) * 0.02):
                concept = "operating_profit_ebit"
                label = "Operating Profit (Subtotal)"

        if stmt_type == "PL":
            if concept in ("admin_expenses", "distribution_cost", "operating_expenses"):
                if default_key in vals_by_yr:
                    pl_opex_sum_cur += abs(vals_by_yr[default_key][0])
                last_pl_label_was_opex = True
            else:
                last_pl_label_was_opex = False

        if not concept or concept.endswith("_header"):
            continue

        # NRL/PAEL Net Revenue guard: if an earlier row captured turnover_net without "net" in its label,
        # and a subsequent row explicitly says "Net revenue"/"Net sales"/"Net turnover", promote earlier to turnover_gross.
        if stmt_type == "PL" and concept == "turnover_net" and re.search(r"\bnet\b", label_lower):
            for sk in slot_keys:
                if "turnover_net" in seen_by_year[sk] and "turnover_gross" not in seen_by_year[sk]:
                    prev_net = next((it for it in items_by_year[sk] if it.concept_code == "turnover_net"), None)
                    if prev_net is not None and not re.search(r"\bnet\b", prev_net.raw_label.lower()):
                        prev_net.concept_code = "turnover_gross"
                        seen_by_year[sk].add("turnover_gross")
                        seen_by_year[sk].discard("turnover_net")

        if stmt_type == "CF":
            if any(h in norm_hdr for h in ("investing activities", "financing activities")):
                cf_past_cfo_adjustments = True
            if concept in ("cash_generated_from_operations", "net_cash_cfo", "net_cash_cfi", "capex", "net_cash_cff"):
                cf_past_cfo_adjustments = True
            if concept == "depreciation_amortisation":
                if cf_past_cfo_adjustments:
                    continue
                is_comb_da = any(
                    k in label_lower
                    for k in (
                        "depreciation and amort",
                        "depreciation & amort",
                        "depreciation, depletion and amort",
                    )
                )
                for sk, (raw_val, raw_txt, prop_val, reason) in vals_by_yr.items():
                    if sk not in cf_da_candidates:
                        continue
                    # Reject tiny note-reference numbers (e.g. Note 7.1, 8.1, 31) masquerading as values
                    if reporting_scale >= 1000.0 and 0 < abs(raw_val) < 100.0:
                        continue
                    yr_num = slot_meta[sk]["yr"]
                    cf_da_candidates[sk].append(
                        (
                            is_comb_da,
                            ExtractedLineItem(
                                concept_code="depreciation_amortisation",
                                raw_label=label,
                                reported_value=abs(raw_val),
                                page_number=pg_num,
                                statement_type="CF",
                                fiscal_year=yr_num,
                                note_ref=note_ref,
                                is_comparative=slot_meta[sk]["is_comp"],
                                bbox=bbox,
                                raw_value_text=raw_txt,
                                proposed_value=abs(prop_val) if prop_val is not None else None,
                                correction_reason=reason,
                            ),
                        )
                    )
                last_mapped_code = concept
                continue

        for sk, (raw_val, raw_txt, prop_val, reason) in vals_by_yr.items():
            if sk not in items_by_year:
                continue
            if concept in seen_by_year[sk]:
                if (
                    stmt_type == "CF"
                    and concept == "net_cash_cfo"
                    and "net cash" in label_lower
                ):
                    prev_cfo = next((it for it in items_by_year[sk] if it.concept_code == "net_cash_cfo"), None)
                    if prev_cfo is not None and "net cash" not in prev_cfo.raw_label.lower():
                        if "cash_generated_from_operations" not in seen_by_year[sk]:
                            prev_cfo.concept_code = "cash_generated_from_operations"
                            seen_by_year[sk].add("cash_generated_from_operations")
                        else:
                            items_by_year[sk].remove(prev_cfo)
                        seen_by_year[sk].discard("net_cash_cfo")
                    else:
                        continue
                else:
                    continue
            if concept in ("eps_basic", "eps_diluted") and abs(raw_val) > 5000:
                continue
            yr_num = slot_meta[sk]["yr"]
            seen_by_year[sk].add(concept)
            items_by_year[sk].append(
                ExtractedLineItem(
                    concept_code=concept,
                    raw_label=label,
                    reported_value=raw_val,
                    page_number=pg_num,
                    statement_type=stmt_type,
                    fiscal_year=yr_num,
                    note_ref=note_ref,
                    is_comparative=slot_meta[sk]["is_comp"],
                    bbox=bbox,
                    raw_value_text=raw_txt,
                    proposed_value=prop_val,
                    correction_reason=reason,
                )
            )
        last_mapped_code = concept

    # Resolve multi-line CF depreciation & amortisation with double-count guard
    if stmt_type == "CF":
        for sk in slot_keys:
            cands = cf_da_candidates.get(sk) or []
            if not cands or "depreciation_amortisation" in seen_by_year[sk]:
                continue
            comb_items = [it for is_c, it in cands if is_c]
            comp_items = [it for is_c, it in cands if not is_c]
            comp_sum = sum(abs(it.reported_value) for it in comp_items)
            if comb_items and (not comp_items or max(abs(it.reported_value) for it in comb_items) >= 0.85 * comp_sum):
                chosen_da = max(comb_items, key=lambda it: abs(it.reported_value))
                items_by_year[sk].append(chosen_da)
                seen_by_year[sk].add("depreciation_amortisation")
            else:
                # Deduplicate identical raw_label + reported_value pairs across wrapped rows, then sum components
                dedup_da: List[ExtractedLineItem] = []
                seen_pairs: set[Tuple[str, float]] = set()
                for _, it in cands:
                    pk = (it.raw_label.strip().lower(), round(abs(it.reported_value), 2))
                    if pk not in seen_pairs:
                        seen_pairs.add(pk)
                        dedup_da.append(it)
                if dedup_da:
                    total_da = sum(abs(it.reported_value) for it in dedup_da)
                    first_da = dedup_da[0]
                    joined_lbl = (
                        first_da.raw_label
                        if len(dedup_da) == 1
                        else (" + ".join(it.raw_label for it in dedup_da))[:245]
                    )
                    any_prop = [it.proposed_value for it in dedup_da if it.proposed_value is not None]
                    sum_prop = (
                        sum(abs(it.proposed_value) if it.proposed_value is not None else abs(it.reported_value) for it in dedup_da)
                        if any_prop
                        else None
                    )
                    items_by_year[sk].append(
                        ExtractedLineItem(
                            concept_code="depreciation_amortisation",
                            raw_label=joined_lbl,
                            reported_value=total_da,
                            page_number=first_da.page_number,
                            statement_type="CF",
                            fiscal_year=first_da.fiscal_year,
                            note_ref=first_da.note_ref,
                            is_comparative=first_da.is_comparative,
                            bbox=first_da.bbox,
                            raw_value_text=first_da.raw_value_text if len(dedup_da) == 1 else f"sum({len(dedup_da)} lines)",
                            proposed_value=sum_prop,
                            correction_reason=first_da.correction_reason if len(dedup_da) == 1 else None,
                        )
                    )
                    seen_by_year[sk].add("depreciation_amortisation")

    # Post-processing: resolve ambiguous subtotals, derive Liabilities, prove typographic repairs
    results: List[ExtractedStatement] = []
    for sk in slot_keys:
        yr = slot_meta[sk]["yr"]
        ptype = slot_meta[sk]["ptype"]
        is_cum = slot_meta[sk]["is_cum"]
        is_comp = slot_meta[sk]["is_comp"]
        base_ped = slot_meta[sk]["ped"]
        items = items_by_year[sk]
        if len(items) < 2:
            continue
        vals = {it.concept_code: it for it in items}

        # PL verbatim unlabeled Net Revenue subtotal rescue (e.g. LUCK FY2023 p.282 where "Revenue" is Gross
        # before "Less: Sales tax / Rebates" and true Net Revenue sits on an unlabeled subtotal row above Cost of sales)
        if stmt_type == "PL" and pl_pre_cos_subtotals.get(sk):
            rev_it = vals.get("turnover_net")
            cos_it = vals.get("cost_of_sales")
            gp_it = vals.get("gross_profit")
            stx_it = vals.get("sales_tax_excise")
            if rev_it and cos_it and gp_it and stx_it and not re.search(r"\bnet\b", rev_it.raw_label.lower()):
                gp_v = gp_it.reported_value
                cos_abs = abs(cos_it.reported_value)
                cur_gap = abs((rev_it.reported_value - cos_abs) - gp_v)
                if cur_gap > max(10.0, abs(gp_v) * 0.015):
                    for pg_n, rv, rt, pv, rsn, bx in pl_pre_cos_subtotals[sk]:
                        cand_v = pv if pv is not None else rv
                        if cand_v > 0 and abs((cand_v - cos_abs) - gp_v) <= max(10.0, abs(gp_v) * 0.005):
                            if "turnover_gross" not in vals:
                                rev_it.concept_code = "turnover_gross"
                                vals["turnover_gross"] = rev_it
                            else:
                                items.remove(rev_it)
                            net_li = ExtractedLineItem(
                                concept_code="turnover_net",
                                raw_label="Net Revenue (Unlabeled Subtotal)",
                                reported_value=rv,
                                page_number=pg_n,
                                statement_type="PL",
                                fiscal_year=yr,
                                is_comparative=is_comp,
                                bbox=bx,
                                raw_value_text=rt,
                                proposed_value=pv,
                                correction_reason=rsn,
                            )
                            items.append(net_li)
                            vals["turnover_net"] = net_li
                            break

        # Derive total_assets / total_liabilities / total_equity from subtotals when unlabelled
        if stmt_type == "BS":
            ncl_it = vals.get("non_current_liabilities")
            cl_it = vals.get("current_liabilities")
            ta_it = vals.get("total_assets")
            ta_target = (ta_it.proposed_value if (ta_it and ta_it.proposed_value) else (ta_it.reported_value if ta_it else None))

            if "total_liabilities" not in vals and liab_subtotals.get(sk):
                for pg_n, rv, rt, pv, rsn, bx in liab_subtotals[sk]:
                    cand_v = pv if pv is not None else rv
                    if ncl_it and cl_it and abs(cand_v - (ncl_it.reported_value + cl_it.reported_value)) <= max(5.0, abs(cand_v) * 0.01):
                        li = ExtractedLineItem("total_liabilities", "Total Liabilities (Subtotal)", rv, pg_n, "BS", yr, is_comparative=is_comp, bbox=bx, raw_value_text=rt, proposed_value=pv, correction_reason=rsn)
                        items.append(li)
                        vals["total_liabilities"] = li
                        break
                    elif ta_target and abs(cand_v - ta_target) <= max(5.0, abs(ta_target) * 0.01):
                        if "total_equity_and_liabilities" not in vals:
                            li = ExtractedLineItem("total_equity_and_liabilities", "Total Equity and Liabilities (Subtotal)", rv, pg_n, "BS", yr, is_comparative=is_comp, bbox=bx, raw_value_text=rt, proposed_value=pv, correction_reason=rsn)
                            items.append(li)
                            vals["total_equity_and_liabilities"] = li

            if "total_liabilities" not in vals and ncl_it and cl_it:
                li = ExtractedLineItem(
                    "total_liabilities",
                    "Derived Total Liabilities (NCL + CL)",
                    ncl_it.reported_value + cl_it.reported_value,
                    cl_it.page_number,
                    "BS",
                    yr,
                    is_comparative=is_comp,
                )
                items.append(li)
                vals["total_liabilities"] = li

            # Audited grand-total fallback: when explicit Total Assets == Total Equity & Liabilities (<0.1%)
            # and Total Equity is extracted, derive Total Liabilities = (E&L - Equity) if missing or if
            # a label-less NCL subtotal guess caused a mismatch (e.g. FCCL FY2026, LUCK FY2026).
            tel_it = vals.get("total_equity_and_liabilities")
            te_it = vals.get("total_equity")
            tl_it = vals.get("total_liabilities")
            if ta_it and tel_it and te_it and ta_it.reported_value > 0:
                if abs(ta_it.reported_value - tel_it.reported_value) <= max(5.0, abs(ta_it.reported_value) * 0.001):
                    implied_tl = tel_it.reported_value - te_it.reported_value
                    if 0 < implied_tl < tel_it.reported_value:
                        need_override = (tl_it is None) or (
                            tl_it.raw_label.startswith("Derived Total Liabilities")
                            and ncl_it is not None
                            and "(Subtotal)" in ncl_it.raw_label
                            and abs(ta_it.reported_value - (te_it.reported_value + tl_it.reported_value)) > max(5.0, abs(ta_it.reported_value) * 0.001)
                        )
                        if need_override:
                            if tl_it is not None and tl_it in items:
                                items.remove(tl_it)
                            li = ExtractedLineItem(
                                "total_liabilities",
                                "Derived Total Liabilities (Audited E&L - Equity)",
                                implied_tl,
                                tel_it.page_number,
                                "BS",
                                yr,
                                is_comparative=is_comp,
                            )
                            items.append(li)
                            vals["total_liabilities"] = li

            if "total_equity" not in vals and equity_subtotals.get(sk):
                chosen = None
                tl_it = vals.get("total_liabilities")
                if ta_target and tl_it:
                    expected_eq = ta_target - tl_it.reported_value
                    for cand in equity_subtotals[sk]:
                        cv = cand[3] if cand[3] is not None else cand[1]
                        if abs(cv - expected_eq) <= max(5.0, abs(ta_target) * 0.005):
                            chosen = cand
                            break
                if chosen is None:
                    chosen = max(equity_subtotals[sk], key=lambda c: (c[3] if c[3] is not None else c[1], equity_subtotals[sk].index(c)))
                pg_n, rv, rt, pv, rsn, bx = chosen
                li = ExtractedLineItem("total_equity", "Total Equity (Subtotal)", rv, pg_n, "BS", yr, is_comparative=is_comp, bbox=bx, raw_value_text=rt, proposed_value=pv, correction_reason=rsn)
                items.append(li)
                vals["total_equity"] = li

        # 3) Strict Proof Gate for Typographic Dot-for-Comma Repairs (Requirement #4)
        audit_notes_list: List[str] = []
        has_unproven_repair = False
        repaired_items = [it for it in items if it.proposed_value is not None]
        if repaired_items:
            raw_errs = validate_statement_items(stmt_type, items)
            test_items = [
                ExtractedLineItem(
                    concept_code=it.concept_code,
                    raw_label=it.raw_label,
                    reported_value=(it.proposed_value if it.proposed_value is not None else it.reported_value),
                    page_number=it.page_number,
                    statement_type=it.statement_type,
                    fiscal_year=it.fiscal_year,
                )
                for it in items
            ]
            # Check structural closure: BS Assets == Equity + Liab OR Assets == NCA + CA; PL PBT - tax == PAT
            rep_errs = validate_statement_items(stmt_type, test_items)
            proved = False
            if not rep_errs and raw_errs:
                proved = True
            elif stmt_type == "BS":
                tvals = {it.concept_code: it.reported_value for it in test_items}
                ta_v = tvals.get("total_assets")
                nca_v, ca_v = tvals.get("non_current_assets"), tvals.get("current_assets")
                te_v, tl_v = tvals.get("total_equity"), tvals.get("total_liabilities")
                if ta_v and te_v is not None and tl_v is not None and abs(ta_v - (te_v + tl_v)) / abs(ta_v) <= 0.001:
                    proved = True
                elif ta_v and nca_v is not None and ca_v is not None and abs(ta_v - (nca_v + ca_v)) / abs(ta_v) <= 0.001:
                    proved = True
            elif stmt_type == "PL":
                tvals = {it.concept_code: it.reported_value for it in test_items}
                pbt_v = tvals.get("profit_before_tax")
                tax_v = tvals.get("income_tax")
                pat_v = tvals.get("profit_after_tax")
                if pbt_v is not None and tax_v is not None and pat_v is not None and pat_v != 0:
                    if abs((pbt_v - abs(tax_v)) - pat_v) / max(abs(pbt_v), 1.0) <= 0.01:
                        proved = True

            for it in repaired_items:
                if it.concept_code in ("eps_basic", "eps_diluted"):
                    has_unproven_repair = True
                    continue
                if proved:
                    ev = f"Verified via accounting identity closure (<0.1% diff): raw={it.raw_value_text} -> {it.proposed_value:g}"
                    audit_notes_list.append(ev)
                    it.reported_value = float(it.proposed_value)
                    it.verification_evidence = ev
                else:
                    has_unproven_repair = True
                    it.verification_evidence = f"Unproven repair (held for review): raw={it.raw_value_text}, proposed={it.proposed_value:g}"
                    audit_notes_list.append(it.verification_evidence)

        # Canonicalize unsigned positive tax expense on PL statements (some PSX filings omit parentheses
        # on tax expense while reporting PBT - Tax = PAT; preserve genuine IAS 12 tax credits where PBT + Tax = PAT)
        if stmt_type == "PL":
            pbt_it = next((it for it in items if it.concept_code == "profit_before_tax"), None)
            tax_it = next((it for it in items if it.concept_code == "income_tax"), None)
            pat_it = next((it for it in items if it.concept_code == "profit_after_tax"), None)
            if pbt_it and tax_it and pat_it and pbt_it.reported_value > 0 and tax_it.reported_value > 0:
                pbt_v = float(pbt_it.reported_value)
                tax_v = float(tax_it.reported_value)
                pat_v = float(pat_it.reported_value)
                tol_exp = max(100.0, 0.02 * abs(pbt_v))
                tol_cred = max(100.0, 0.05 * abs(pbt_v))
                if abs((pbt_v - tax_v) - pat_v) <= tol_exp and abs((pbt_v + tax_v) - pat_v) > tol_cred:
                    tax_it.reported_value = -abs(tax_v)
                    ev_tax = f"Canonicalized unsigned tax expense to negative (PBT - Tax = PAT): raw={tax_it.raw_value_text}"
                    tax_it.verification_evidence = ev_tax
                    audit_notes_list.append(ev_tax)

        if is_interim:
            yr_period_end = base_ped
        else:
            m_dt = re.match(r"20\d{2}-(\d{2})-(\d{2})", base_ped)
            if m_dt:
                mm, dd = int(m_dt.group(1)), int(m_dt.group(2))
                last_day = calendar.monthrange(yr, mm)[1]
                yr_period_end = f"{yr}-{mm:02d}-{min(dd, last_day):02d}"
            else:
                yr_period_end = f"{yr}-06-30"

        v_status, val_errors, conf_score = classify_statement_validation(
            stmt_type=stmt_type,
            items=items,
            sector_code=sector_code,
            reporting_scale=reporting_scale,
            has_unproven_repair=has_unproven_repair,
        )

        results.append(
            ExtractedStatement(
                ticker=ticker,
                fiscal_year=yr,
                period_end_date=yr_period_end,
                period_type=ptype,
                is_cumulative_ytd=is_cum,
                basis=basis,
                statement_type=stmt_type,
                currency="PKR",
                reporting_scale=reporting_scale,
                reported_unit=scale_to_reported_unit(reporting_scale),
                source_file=source_file,
                source_sha256=source_sha256,
                source_fiscal_year=source_fiscal_year,
                extraction_method=extraction_method,
                is_comparative_column=is_comp,
                line_items=items,
                validation_errors=val_errors,
                validation_status=v_status,
                confidence_score=conf_score,
                audit_notes="; ".join(audit_notes_list) if audit_notes_list else None,
                page_numbers=sorted({pg for pg, _ in pages_rows}),
            )
        )
    return results


def validate_statement_items(
    stmt_type: str,
    items: List[ExtractedLineItem],
    sector_code: str = "",
) -> List[str]:
    """Enforce financial invariant checks within rounding tolerance (returns list of error strings)."""
    errors: List[str] = []
    vals = {it.concept_code: it.reported_value for it in items}
    is_bank = sector_code in BANK_SECTOR_CODES

    if stmt_type == "BS":
        ta = vals.get("total_assets")
        te = vals.get("total_equity")
        tl = vals.get("total_liabilities")
        if ta is None:
            errors.append("Missing total_assets")
        if te is None:
            errors.append("Missing total_equity")
        if tl is None:
            errors.append("Missing total_liabilities")
        if ta is not None and te is not None and tl is not None:
            diff = abs(ta - (te + tl))
            if diff > max(5.0, abs(ta) * 0.001):
                errors.append(f"BS identity mismatch: Assets={ta:,.0f} vs Equity+Liab={te + tl:,.0f} (diff={diff:,.0f})")
        if not is_bank and ta is not None and ta > 0:
            ca = vals.get("current_assets")
            nca = vals.get("non_current_assets")
            if ca is not None and ca > ta * 1.005:
                errors.append(f"BS anomaly: current_assets={ca:,.0f} exceeds total_assets={ta:,.0f}")
            if nca is not None and nca > ta * 1.005:
                errors.append(f"BS anomaly: non_current_assets={nca:,.0f} exceeds total_assets={ta:,.0f}")

    elif stmt_type == "PL":
        rev = vals.get("turnover_net") or vals.get("total_bank_income")
        pat = vals.get("profit_after_tax")
        if rev is None:
            errors.append("Missing revenue / bank income")
        if pat is None:
            errors.append("Missing profit_after_tax")
        if not is_bank:
            cos = vals.get("cost_of_sales")
            gp = vals.get("gross_profit")
            if rev is not None and cos is not None and gp is not None:
                expected_gp = rev - abs(cos) if cos > 0 else rev + cos
                gp_ok = abs(gp - expected_gp) <= max(5.0, abs(rev) * 0.005)
                if not gp_ok and sector_code in ("E_AND_P", "Oil & Gas Exploration Companies"):
                    opex = vals.get("operating_expenses")
                    if opex is not None:
                        expected_gp_ep = rev - (abs(cos) + abs(opex))
                        if abs(gp - expected_gp_ep) <= max(5.0, abs(rev) * 0.005):
                            gp_ok = True
                if not gp_ok:
                    errors.append(f"Gross profit arithmetic check: GP={gp:,.0f} vs Rev-COS={expected_gp:,.0f}")
        pbt = vals.get("profit_before_tax")
        tax = vals.get("income_tax") if vals.get("income_tax") is not None else vals.get("taxation")
        levy = vals.get("levy_final_tax")
        if pbt is not None and tax is not None and pat is not None and abs(pbt) > 0:
            tol_p = max(5.0, abs(pbt) * 0.05)
            tax_ok = (
                abs((pbt - abs(tax)) - pat) <= tol_p
                or abs((pbt + tax) - pat) <= tol_p
                or (levy is not None and (
                    abs((pbt - abs(tax) - abs(levy)) - pat) <= tol_p
                    or abs((pbt + tax + levy) - pat) <= tol_p
                ))
            )
            if not tax_ok:
                errors.append(f"PL tax reconciliation mismatch: PBT={pbt:,.0f}, Tax={tax:,.0f}, PAT={pat:,.0f}")

    elif stmt_type == "CF":
        cfo = vals.get("net_cash_cfo") or vals.get("operating_cash_flow")
        if cfo is None:
            errors.append("Missing net_cash_cfo")
        beg = vals.get("cash_beginning")
        chg = vals.get("net_change_in_cash")
        end = vals.get("cash_ending")
        if beg is None or end is None or chg is None:
            errors.append("Missing CF cash reconciliation lines (cash_beginning/net_change_in_cash/cash_ending)")
        else:
            if abs((beg + chg) - end) > max(5.0, abs(end) * 0.03):
                errors.append(f"CF cash roll-forward mismatch: Begin+NetChange={beg + chg:,.0f} vs Ending={end:,.0f}")
        cfi = vals.get("net_cash_cfi")
        cff = vals.get("net_cash_cff")
        if cfo is not None and cfi is not None and cff is not None and chg is not None:
            calc = cfo + cfi + cff
            if abs(calc - chg) > max(5.0, abs(chg) * 0.03, abs(cfo) * 0.01):
                errors.append(f"CF continuity check: CFO+CFI+CFF={calc:,.0f} vs NetChange={chg:,.0f}")

    return errors


def classify_statement_validation(
    stmt_type: str,
    items: List[ExtractedLineItem],
    sector_code: str = "",
    bs_cash_pkr: Optional[float] = None,
    reporting_scale: float = 1000.0,
    has_unproven_repair: bool = False,
) -> Tuple[str, List[str], float]:
    """
    Classify a statement into VERIFIED, REVIEW_REQUIRED, or REJECTED along with
    validation error notes and a numeric confidence_score [0.0, 1.0].
    """
    errors = validate_statement_items(stmt_type, items, sector_code=sector_code)
    vals = {it.concept_code: it.reported_value for it in items}
    is_bank = sector_code in BANK_SECTOR_CODES

    # Cross-statement CF vs BS Cash check (Requirement #5)
    if stmt_type == "CF" and bs_cash_pkr is not None and bs_cash_pkr > 0:
        cf_end = vals.get("cash_ending")
        if cf_end is not None and cf_end > 0:
            cf_end_pkr = cf_end * reporting_scale
            ratio = max(cf_end_pkr, bs_cash_pkr) / min(cf_end_pkr, bs_cash_pkr)
            if ratio > 200.0:
                errors.append(f"CF vs BS cash scale mismatch: CF_ending={cf_end_pkr:,.0f} PKR vs BS_cash={bs_cash_pkr:,.0f} PKR ({ratio:.1f}x)")

    # Determine severity -> VERIFIED / REVIEW_REQUIRED / REJECTED
    if not errors and not has_unproven_repair:
        return "VERIFIED", [], 0.98

    hard_reject = False
    if stmt_type == "BS":
        ta, te, tl = vals.get("total_assets"), vals.get("total_equity"), vals.get("total_liabilities")
        if ta is None or te is None or tl is None:
            hard_reject = True
        elif abs(ta - (te + tl)) / max(abs(ta), 1.0) > 0.05:
            hard_reject = True
        if not is_bank and ta is not None and ta > 0:
            if (vals.get("current_assets") or 0) > ta * 1.005 or (vals.get("non_current_assets") or 0) > ta * 1.005:
                hard_reject = True
    elif stmt_type == "PL":
        if vals.get("profit_after_tax") is None or (vals.get("turnover_net") is None and vals.get("total_bank_income") is None):
            hard_reject = True
    elif stmt_type == "CF":
        if vals.get("net_cash_cfo") is None and vals.get("operating_cash_flow") is None:
            hard_reject = True
        if any("scale mismatch" in e for e in errors):
            hard_reject = True

    if hard_reject:
        return "REJECTED", errors, 0.20
    return "REVIEW_REQUIRED", errors, 0.65


# ---------------------------------------------------------------------------
# Coordinate-Aware Tesseract OCR Helpers (Scanned / CMap-Garbled PDFs)
# ---------------------------------------------------------------------------

def _pixmap_to_gray_pil(pix: fitz.Pixmap) -> Image.Image:
    mode = "RGB" if pix.n < 4 else "RGBA"
    img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
    gray = ImageOps.grayscale(img)
    return ImageOps.autocontrast(gray)


def _ocr_pil_to_text(enhanced_img: Image.Image, psm: int = 6) -> str:
    return _nfkc(pytesseract.image_to_string(enhanced_img, config=f"--psm {psm}"))


def _ocr_image_to_text(pix: fitz.Pixmap, psm: int = 6) -> str:
    return _ocr_pil_to_text(_pixmap_to_gray_pil(pix), psm=psm)


def _ocr_pil_to_word_rows(enhanced_img: Image.Image, dpi: int = 300, psm: int = 6) -> Tuple[str, List[List[Tuple[float, float, float, float, str]]]]:
    """Run coordinate-aware Tesseract image_to_data on a preprocessed PIL image."""
    data = pytesseract.image_to_data(enhanced_img, config=f"--psm {psm}", output_type=pytesseract.Output.DICT)

    scale = 72.0 / float(dpi)
    words: List[Tuple[float, float, float, float, str]] = []
    n_tok = len(data.get("text", []))
    lines_txt: List[str] = []
    cur_line_id = None
    cur_words: List[str] = []

    for i in range(n_tok):
        txt = _nfkc(str(data["text"][i] or "")).strip()
        if not txt:
            continue
        x0 = float(data["left"][i]) * scale
        y0 = float(data["top"][i]) * scale
        x1 = x0 + float(data["width"][i]) * scale
        y1 = y0 + float(data["height"][i]) * scale
        words.append((x0, y0, x1, y1, txt))
        lid = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        if lid != cur_line_id:
            if cur_words:
                lines_txt.append(" ".join(cur_words))
            cur_line_id = lid
            cur_words = [txt]
        else:
            cur_words.append(txt)
    if cur_words:
        lines_txt.append(" ".join(cur_words))

    if not words:
        return "", []

    sorted_words = sorted(words, key=lambda w: (w[1], w[0]))
    rows: List[List[Tuple[float, float, float, float, str]]] = []
    cur_row: List[Tuple[float, float, float, float, str]] = []
    cur_y: Optional[float] = None
    for w in sorted_words:
        if cur_y is None or abs(w[1] - cur_y) <= 4.5:
            cur_row.append(w)
            if cur_y is None:
                cur_y = w[1]
        else:
            rows.append(sorted(cur_row, key=lambda item: item[0]))
            cur_row = [w]
            cur_y = w[1]
    if cur_row:
        rows.append(sorted(cur_row, key=lambda item: item[0]))

    return "\n".join(lines_txt), rows


def _ocr_pixmap_to_word_rows(pix: fitz.Pixmap, dpi: int = 300, psm: int = 6) -> Tuple[str, List[List[Tuple[float, float, float, float, str]]]]:
    """Run coordinate-aware Tesseract image_to_data and cluster tokens into PDF-scale visual rows."""
    return _ocr_pil_to_word_rows(_pixmap_to_gray_pil(pix), dpi=dpi, psm=psm)


def _ocr_text_to_synthetic_rows(text: str) -> List[List[Tuple[float, float, float, float, str]]]:
    """Fallback synthetic coordinate builder if only plain OCR text is cached."""
    rows: List[List[Tuple[float, float, float, float, str]]] = []
    for idx, line in enumerate(_nfkc(text).splitlines()):
        line = line.strip()
        if not line:
            continue
        tokens = line.split()
        row: List[Tuple[float, float, float, float, str]] = []
        non_num_tokens: List[str] = []
        num_tokens_only: List[str] = []
        for t in tokens:
            if parse_number(t) is not None and len(num_tokens_only) < 3 and len(non_num_tokens) >= 1:
                num_tokens_only.append(t)
            else:
                non_num_tokens.append(t)
        x = 50.0
        y = float(idx * 12)
        for t in non_num_tokens:
            row.append((x, y, x + len(t) * 5.0, y + 10.0, t))
            x += len(t) * 5.0 + 4.0
        if len(num_tokens_only) == 1:
            row.append((380.0, y, 430.0, y + 10.0, num_tokens_only[0]))
        elif len(num_tokens_only) == 2:
            row.append((380.0, y, 430.0, y + 10.0, num_tokens_only[0]))
            row.append((480.0, y, 530.0, y + 10.0, num_tokens_only[1]))
        elif len(num_tokens_only) >= 3:
            row.append((280.0, y, 300.0, y + 10.0, num_tokens_only[0]))
            row.append((380.0, y, 430.0, y + 10.0, num_tokens_only[-2]))
            row.append((480.0, y, 530.0, y + 10.0, num_tokens_only[-1]))
        if row:
            rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Main PDF Extractor Class
# ---------------------------------------------------------------------------

class PDFExtractor:
    """Extracts primary financial statements from a single PDF with full provenance."""

    def __init__(
        self,
        pdf_path: str,
        ticker: str,
        fye_month_hint: int = 6,
        sector_code: str = "",
        ocr_cache_dir: Optional[Path] = None,
        save_artifacts: bool = False,
        is_interim: Optional[bool] = None,
    ):
        self.pdf_path = pdf_path
        self.ticker = ticker
        self.fye_month_hint = fye_month_hint
        self.sector_code = sector_code
        self.sha256 = sha256_file(pdf_path)
        self.filename = Path(pdf_path).name
        self.source_fiscal_year = extract_fy_from_filename(self.filename)
        from backend.app.core import ROOT_DIR
        self.ocr_cache_dir = ocr_cache_dir or (ROOT_DIR / "data/extracted/ocr")
        self.save_artifacts = save_artifacts
        self.is_interim = (
            is_interim
            if is_interim is not None
            else any(k in pdf_path.lower() for k in ("quarterly", "interim", "quarter"))
        )

    def extract(self, enable_ocr_fallback: bool = True) -> List[ExtractedStatement]:
        doc = fitz.open(self.pdf_path)
        try:
            statements = self._extract_digital(doc, enable_ocr_fallback=enable_ocr_fallback)
            if not statements and enable_ocr_fallback:
                statements = self._extract_via_tesseract_ocr(doc)
            if self.save_artifacts:
                self._save_extraction_artifact(statements)
            return statements
        finally:
            doc.close()

    def _split_virtual_views(self, page: fitz.Page) -> List[Tuple[Optional[fitz.Rect], str, List[List[Tuple[float, float, float, float, str]]]]]:
        """Split 2-up landscape book-spread pages (e.g. PPL, HCAR, PRL) into left and right virtual pages with normalized x-coords."""
        rect = page.rect
        if rect.width > rect.height * 1.15 and rect.width >= 780.0:
            mid = rect.width / 2.0
            left_clip = fitz.Rect(0, 0, mid, rect.height)
            right_clip = fitz.Rect(mid, 0, rect.width, rect.height)
            l_txt = _nfkc(page.get_text("text", clip=left_clip))
            r_txt = _nfkc(page.get_text("text", clip=right_clip))
            l_rows = cluster_words_into_rows(page, clip=left_clip) if len(l_txt.strip()) > 60 else []
            r_rows_raw = cluster_words_into_rows(page, clip=right_clip) if len(r_txt.strip()) > 60 else []
            r_rows = [
                [(x0 - mid, y0, x1 - mid, y1, txt) for x0, y0, x1, y1, txt in row]
                for row in r_rows_raw
            ]
            if l_rows and r_rows:
                return [(left_clip, l_txt, l_rows), (right_clip, r_txt, r_rows)]
        raw_text = _nfkc(page.get_text("text"))
        return [(None, raw_text, cluster_words_into_rows(page))]

    def _extract_digital(self, doc: fitz.Document, enable_ocr_fallback: bool = True) -> List[ExtractedStatement]:
        n_pages = len(doc)
        sample_step = max(1, n_pages // 20)
        if sum(1 for i in range(0, n_pages, sample_step) if len(doc[i].get_text().strip()) > 80) < 2:
            return []

        matched_pages: List[Tuple[int, str, str, float, str, List[List[Tuple[float, float, float, float, str]]], int, Optional[str]]] = []
        period_end_date: Optional[str] = None
        fiscal_year = self.source_fiscal_year or 2024
        running_basis = "UNCONSOLIDATED"
        prev_view_bs_needs_assets: Optional[Tuple[str, float, str]] = None
        detected_interim = self.is_interim
        max_cols = 4 if self.is_interim else 3

        for i in range(n_pages):
            page = doc[i]
            full_raw = _nfkc(page.get_text("text"))
            if len(full_raw.strip()) < 80:
                continue
            fl = re.sub(r"\s+", " ", full_raw).lower()
            # Track financial statement section basis ONLY from explicit auditor report / section divider headings
            if "auditor" in fl[:350] or (len(full_raw.strip()) < 500 and "financial statements" in fl):
                if "unconsolidated financial statements" in fl[:450] or "audit of the unconsolidated" in fl[:450]:
                    running_basis = "UNCONSOLIDATED"
                elif "consolidated financial statements" in fl[:450] or "audit of the consolidated" in fl[:450]:
                    running_basis = "CONSOLIDATED"

            for clip, view_text, rows in self._split_virtual_views(page):
                if len(view_text.strip()) < 80 or not rows:
                    continue

                # Selectively OCR garbled CMap pages ONLY when they appear to be a primary statement page
                used_ocr_fallback = False
                vl = view_text.lower()
                if enable_ocr_fallback and _is_garbled_text(view_text):
                    if any(k in vl for k in ("statement of financial position", "statement of profit", "statement of cash", "balance sheet", "profit and loss", "cash flow statement")):
                        pix = page.get_pixmap(dpi=300, clip=clip) if clip is not None else page.get_pixmap(dpi=300)
                        ocr_txt, ocr_rows = _ocr_pixmap_to_word_rows(pix, dpi=300, psm=6)
                        if ocr_rows and ("statement of" in ocr_txt.lower() or "total assets" in ocr_txt.lower() or "cash flow" in ocr_txt.lower()):
                            view_text = ocr_txt
                            rows = ocr_rows
                            used_ocr_fallback = True
                            vl = view_text.lower()

                if not detected_interim and "annual" not in self.filename.lower() and "condensed interim" in vl[:450]:
                    detected_interim = True
                    max_cols = 4

                vl_norm = re.sub(r"\s*[-–—]\s*", "-", vl)
                top_text = " ".join(" ".join(w[4] for w in r) for r in rows[:14])
                stmt_type, basis = detect_statement_header(top_text, full_page_text=view_text)
                if stmt_type is None:
                    stmt_type, basis = _detect_structural_statement(rows, view_text, inherited_basis=running_basis, max_cols=max_cols)
                elif basis == "UNCONSOLIDATED" and "unconsolidated" not in vl and "separate financial" not in vl:
                    if "consolidated" not in vl[:400]:
                        basis = running_basis

                # Handle 2-up landscape BS continuation (both same-page RIGHT half and next-page LEFT half)
                if stmt_type is None and prev_view_bs_needs_assets is not None:
                    if (
                        ("non-current assets" in vl_norm or "non current assets" in vl_norm or "current assets" in vl_norm)
                        and any(k in vl for k in ("property, plant", "operating fixed assets", "fixed assets", "total assets", "cash and bank", "cash and cash equivalents", "stores", "trade debts"))
                        and not any(ex in vl[:500] for ex in ("statement of profit", "notes to", "vertical analysis", "horizontal analysis", "six years", "ten years", "summary of"))
                    ):
                        stmt_type = "BS"
                        basis = prev_view_bs_needs_assets[0]
                prev_view_bs_needs_assets = None

                if stmt_type is None:
                    continue
                if not re.search(r"\d[\d,]{3,}", view_text):
                    continue

                ordered_cols = _find_ordered_year_columns(rows, max_rows=22) if detected_interim else []
                ycols = _find_year_columns(rows, max_cols=max_cols)
                n_cols = len(ordered_cols) if ordered_cols else len(ycols)
                if n_cols > max_cols:
                    continue

                scale = detect_scale(view_text)
                parsed = parse_period_end(view_text, self.fye_month_hint)
                pg_ped = parsed[1] if parsed else None
                if parsed and period_end_date is None:
                    fiscal_year, period_end_date = parsed
                method = "TESSERACT_OCR_V5" if used_ocr_fallback else "PYMUPDF_COORDS"
                matched_pages.append((i + 1, stmt_type, basis, scale, method, rows, n_cols, pg_ped))

                if stmt_type == "BS" and "total assets" not in vl and "non-current assets" not in vl_norm and "non current assets" not in vl_norm:
                    if clip is not None:
                        prev_view_bs_needs_assets = (basis, scale, method)
                    elif i + 1 < n_pages:
                        # Handle 2-page 1-up BS continuation where Assets sits on page i+1 without repeating BS title (e.g. FFC, MLCF)
                        next_pg = doc[i + 1]
                        next_raw = _nfkc(next_pg.get_text("text"))
                        nl = next_raw.lower()
                        nl_norm = re.sub(r"\s*[-–—]\s*", "-", nl)
                        if (
                            ("non-current assets" in nl_norm or "non current assets" in nl_norm or "current assets" in nl_norm)
                            and any(k in nl for k in ("property, plant", "operating fixed assets", "fixed assets", "total assets", "cash and bank", "cash and cash equivalents", "stores", "trade debts"))
                            and not any(ex in nl[:500] for ex in ("statement of profit", "notes to", "note ", "vertical analysis", "horizontal analysis", "six years", "ten years", "summary of"))
                        ):
                            next_rows = cluster_words_into_rows(next_pg)
                            next_ycols = _find_year_columns(next_rows, max_cols=max_cols)
                            if 2 <= len(next_ycols) <= max_cols:
                                matched_pages.append((i + 2, "BS", basis, detect_scale(next_raw), method, next_rows, len(next_ycols), pg_ped))

        if not matched_pages:
            return []

        file_interim_ped = extract_period_end_from_filename(self.filename) if detected_interim else None
        if file_interim_ped:
            period_end_date = file_interim_ped
            fiscal_year = int(file_interim_ped[:4])
        elif period_end_date is None:
            last_day = calendar.monthrange(fiscal_year, self.fye_month_hint)[1]
            period_end_date = f"{fiscal_year}-{self.fye_month_hint:02d}-{last_day:02d}"

        # Group contiguous pages into clusters; allow multiple non-contiguous clusters per (basis, stmt_type)
        clusters: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for pg_num, stmt_type, basis, scale, method, rows, n_ycols, pg_ped in matched_pages:
            if file_interim_ped:
                # Never let a comparative audited FYE BS column override the explicit interim filing period end
                if not pg_ped or int(pg_ped[5:7]) == self.fye_month_hint:
                    pg_ped = file_interim_ped
            key = (basis, stmt_type)
            clist = clusters.setdefault(key, [])
            if clist and (pg_num - clist[-1]["pages"][-1][0] <= 2) and len(clist[-1]["pages"]) < 4:
                clist[-1]["pages"].append((pg_num, rows))
                if method == "TESSERACT_OCR_V5":
                    clist[-1]["method"] = "TESSERACT_OCR_V5"
                if not clist[-1].get("ped") and pg_ped:
                    clist[-1]["ped"] = pg_ped
            elif 2 <= n_ycols <= max_cols:
                clist.append({"scale": scale, "method": method, "pages": [(pg_num, rows)], "ped": pg_ped})

        results: List[ExtractedStatement] = []
        for (basis, stmt_type), clist in clusters.items():
            for info in clist:
                use_ped = info.get("ped") or period_end_date
                stmts = extract_statement_pages_from_rows(
                    pages_rows=info["pages"],
                    stmt_type=stmt_type,
                    basis=basis,
                    default_current_yr=fiscal_year,
                    period_end_date=use_ped,
                    reporting_scale=info["scale"],
                    source_file=self.filename,
                    source_sha256=self.sha256,
                    ticker=self.ticker,
                    extraction_method=info["method"],
                    sector_code=self.sector_code,
                    source_fiscal_year=self.source_fiscal_year,
                    is_interim=detected_interim,
                    fye_month_hint=self.fye_month_hint,
                )
                results.extend(stmts)
        if not detected_interim:
            self._backfill_cf_da_from_notes(doc, results)
        return results

    def _backfill_cf_da_from_notes(self, doc: fitz.Document, results: List[ExtractedStatement]) -> None:
        """
        When a PSX Cash Flow Statement starts at 'Cash generated from operations (Note X)'
        without listing D&A on the face of the CF statement, extract & sum non-cash D&A
        from the corresponding 'Cash generated from operations' / 'Adjustments for non-cash items' note.
        """
        missing_cf = [
            st for st in results
            if st.statement_type == "CF"
            and not any(li.concept_code == "depreciation_amortisation" for li in st.line_items)
        ]
        if not missing_cf:
            return

        target_years = {st.fiscal_year for st in missing_cf}
        note_da_by_basis_yr: Dict[Tuple[str, int], Tuple[float, float, str, int]] = {}
        running_basis = "UNCONSOLIDATED"

        for p_idx in range(len(doc)):
            page = doc[p_idx]
            full_raw = _nfkc(page.get_text("text"))
            if len(full_raw.strip()) < 100:
                continue
            fl = re.sub(r"\s+", " ", full_raw).lower()
            if "auditor" in fl[:350] or (len(full_raw.strip()) < 500 and "financial statements" in fl):
                if "unconsolidated financial statements" in fl[:450] or "audit of the unconsolidated" in fl[:450]:
                    running_basis = "UNCONSOLIDATED"
                elif "consolidated financial statements" in fl[:450] or "audit of the consolidated" in fl[:450]:
                    running_basis = "CONSOLIDATED"
            if "depreciation" not in fl:
                continue
            if not any(k in fl for k in ("cash generated from operations", "adjustments for non-cash", "adjustments for:", "profit before tax", "profit before levy")):
                continue
            if any(ex in fl[:500] for ex in ("six years", "ten years", "horizontal analysis", "vertical analysis", "summary of significant accounting")):
                continue

            for _, view_text, rows in self._split_virtual_views(page):
                vl = view_text.lower()
                if "depreciation" not in vl:
                    continue
                if not any(k in vl for k in ("cash generated from operations", "adjustments for", "profit before tax", "profit before levy")):
                    continue
                ycols = _find_year_columns(rows, max_cols=3)
                if len(ycols) < 2 or not (set(ycols.keys()) & target_years):
                    continue
                v_basis = running_basis
                if "unconsolidated" in vl[:400] or "separate" in vl[:400]:
                    v_basis = "UNCONSOLIDATED"
                elif "consolidated" in vl[:400]:
                    v_basis = "CONSOLIDATED"
                note_scale = detect_scale(view_text)
                sorted_y = sorted(ycols.keys(), reverse=True)
                def_yr = sorted_y[0]

                yr_cands: Dict[int, List[Tuple[bool, str, float]]] = {y: [] for y in sorted_y}
                for r in rows:
                    lbl, vals_yr, _, _ = _split_row_label_and_numbers(r, ycols, def_yr)
                    if not lbl or not vals_yr:
                        continue
                    ll = lbl.lower()
                    if any(stop in ll for stop in ("working capital changes", "effect on cash flows", "cash generated from operations")):
                        if yr_cands and any(yr_cands.values()):
                            break
                    mapped = _map_label(lbl, "CF")
                    if mapped != "depreciation_amortisation":
                        continue
                    is_comb = any(k in ll for k in ("depreciation and amort", "depreciation & amort", "depreciation, depletion and amort"))
                    for yk, (rv, _, pv, _) in vals_yr.items():
                        if yk not in yr_cands:
                            continue
                        use_v = abs(pv) if (pv is not None and abs(pv) > abs(rv) * 50) else abs(rv)
                        if note_scale >= 1000.0 and 0 < use_v < 100.0:
                            continue
                        if note_scale == 1.0 and 0 < use_v < 50_000.0:
                            continue
                        yr_cands[yk].append((is_comb, lbl, use_v))

                for yk, clist in yr_cands.items():
                    if not clist:
                        continue
                    comb = [c for c in clist if c[0]]
                    comps = [c for c in clist if not c[0]]
                    comp_s = sum(c[2] for c in comps)
                    if comb and (not comps or max(c[2] for c in comb) >= 0.85 * comp_s):
                        best_c = max(comb, key=lambda c: c[2])
                        tot_v, lbl_str = best_c[2], best_c[1]
                    else:
                        seen_p: set[Tuple[str, float]] = set()
                        ded: List[Tuple[str, float]] = []
                        for _, lb, vv in clist:
                            pk = (lb.strip().lower(), round(vv, 2))
                            if pk not in seen_p:
                                seen_p.add(pk)
                                ded.append((lb, vv))
                        tot_v = sum(vv for _, vv in ded)
                        lbl_str = ded[0][0] if len(ded) == 1 else (" + ".join(lb for lb, _ in ded))[:220]
                    pkr_val = tot_v * note_scale
                    if pkr_val >= 500_000.0 and (v_basis, yk) not in note_da_by_basis_yr:
                        note_da_by_basis_yr[(v_basis, yk)] = (tot_v, note_scale, f"{lbl_str} (CFO Note)", p_idx + 1)

        for st in missing_cf:
            hit = note_da_by_basis_yr.get((st.basis, st.fiscal_year))
            if not hit:
                continue
            raw_tot, n_scale, n_lbl, n_pg = hit
            # Align note value to CF statement's reporting_scale
            cf_sc = st.reporting_scale or 1000.0
            conv_val = raw_tot * (n_scale / cf_sc)
            cfo_it = next((li for li in st.line_items if li.concept_code in ("net_cash_cfo", "cash_generated_from_operations")), None)
            # Sanity check: if note_scale was misdetected as 1.0 on a '000 note (e.g. SAZEW), check magnitude vs CFO
            if cfo_it and abs(cfo_it.reported_value) > 0:
                ratio_cfo = abs(conv_val) / abs(cfo_it.reported_value)
                if ratio_cfo < 0.0005 and 0.005 <= (ratio_cfo * 1000.0) <= 2.5:
                    conv_val *= 1000.0
            if conv_val * cf_sc >= 500_000.0:
                st.line_items.append(
                    ExtractedLineItem(
                        concept_code="depreciation_amortisation",
                        raw_label=n_lbl[:250],
                        reported_value=round(conv_val, 3),
                        page_number=n_pg,
                        statement_type="CF",
                        fiscal_year=st.fiscal_year,
                        is_comparative=st.is_comparative_column,
                    )
                )

    def _extract_via_tesseract_ocr(self, doc: fitz.Document) -> List[ExtractedStatement]:
        """Targeted coordinate-aware Tesseract OCR for scanned PDFs."""
        n_pages = len(doc)
        if n_pages == 0:
            return []

        file_interim_ped = extract_period_end_from_filename(self.filename) if self.is_interim else None
        if file_interim_ped:
            period_end_date = file_interim_ped
            fiscal_year = int(file_interim_ped[:4])
        else:
            fiscal_year = self.source_fiscal_year or 2024
            last_day = calendar.monthrange(fiscal_year, self.fye_month_hint)[1]
            period_end_date = f"{fiscal_year}-{self.fye_month_hint:02d}-{last_day:02d}"

        cache_file = self.ocr_cache_dir / self.ticker / f"{Path(self.filename).stem}_tesseract_v2.json"
        if cache_file.exists():
            try:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if cached.get("sha256") == self.sha256 and cached.get("ocr_pages"):
                    return self._parse_cached_ocr(cached, fiscal_year, period_end_date)
            except Exception:
                pass

        # Seed candidate pages directly from Phase 1 OCR index if SHA-256 matches (avoids re-scanning whole PDF)
        candidate_pages: Dict[int, Tuple[str, str]] = {}
        legacy_cache = self.ocr_cache_dir / self.ticker / f"{Path(self.filename).stem}_tesseract.json"
        if legacy_cache.exists():
            try:
                leg = json.loads(legacy_cache.read_text(encoding="utf-8"))
                if leg.get("sha256") == self.sha256 and leg.get("ocr_pages"):
                    for p in leg["ocr_pages"]:
                        pidx = int(p["page_number"]) - 1
                        if 0 <= pidx < n_pages and p.get("stmt_type"):
                            candidate_pages[pidx] = (p["stmt_type"], p.get("basis", "UNCONSOLIDATED"))
            except Exception:
                pass

        if not candidate_pages:
            # Scan image-only pages directly first (mixed PDFs with digital narrative + scanned statements like PPL_Q), else stride 3 across 20%-90%
            start_idx = max(0, int(n_pages * 0.20))
            end_idx = min(n_pages, int(n_pages * 0.90))
            img_indices = [idx for idx in range(1, n_pages) if len(doc[idx].get_text("text").strip()) < 80]
            scan_indices = img_indices[:18] if (0 < len(img_indices) <= 24) else list(range(start_idx, end_idx, 3))
            crop_jobs: List[Tuple[int, Image.Image]] = []
            for idx in scan_indices:
                page = doc[idx]
                rect = page.rect
                pix = page.get_pixmap(dpi=85, clip=fitz.Rect(0, 0, rect.width, rect.height * 0.28))
                crop_jobs.append((idx, _pixmap_to_gray_pil(pix)))

            def _scan_hdr(item: Tuple[int, Image.Image]) -> Tuple[int, Optional[str], str]:
                i_pg, pil_img = item
                st, bas = detect_statement_header(_ocr_pil_to_text(pil_img, psm=6))
                return i_pg, st, bas

            hits: List[Tuple[int, str, str]] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                for i_pg, st, bas in pool.map(_scan_hdr, crop_jobs):
                    if st:
                        hits.append((i_pg, st, bas))

            nbr_jobs: List[Tuple[int, str, str, Image.Image]] = []
            for idx, stmt_type, basis in hits:
                candidate_pages[idx] = (stmt_type, basis)
                for nbr in (idx - 2, idx - 1, idx + 1, idx + 2):
                    if 0 <= nbr < n_pages and nbr not in candidate_pages:
                        npix = doc[nbr].get_pixmap(dpi=85, clip=fitz.Rect(0, 0, doc[nbr].rect.width, doc[nbr].rect.height * 0.28))
                        nbr_jobs.append((nbr, stmt_type, basis, _pixmap_to_gray_pil(npix)))

            if nbr_jobs:
                def _scan_nbr(item: Tuple[int, str, str, Image.Image]) -> Tuple[int, Optional[str], str]:
                    nbr_i, parent_st, parent_bas, pil_img = item
                    ntxt = _ocr_pil_to_text(pil_img, psm=6)
                    nst, nbas = detect_statement_header(ntxt)
                    if nst:
                        return nbr_i, nst, nbas
                    if ("assets" in ntxt.lower() and parent_st == "BS") or ("financing activities" in ntxt.lower() and parent_st == "CF"):
                        return nbr_i, parent_st, parent_bas
                    return nbr_i, None, parent_bas

                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    for nbr_i, nst, nbas in pool.map(_scan_nbr, nbr_jobs):
                        if nst:
                            candidate_pages[nbr_i] = (nst, nbas)

        # Render full 300-DPI images on main thread, then extract word coordinates in parallel across 4 threads
        full_jobs: List[Tuple[int, str, str, Image.Image]] = []
        for idx in sorted(candidate_pages.keys()):
            stmt_type, basis = candidate_pages[idx]
            pix = doc[idx].get_pixmap(dpi=300)
            full_jobs.append((idx, stmt_type, basis, _pixmap_to_gray_pil(pix)))

        ocr_pages_payload: List[Dict[str, Any]] = []
        if full_jobs:
            def _extract_full(item: Tuple[int, str, str, Image.Image]) -> Dict[str, Any]:
                pg_idx, st_type, bas, pil_img = item
                full_txt, word_rows = _ocr_pil_to_word_rows(pil_img, dpi=300, psm=6)
                return {
                    "page_number": pg_idx + 1,
                    "stmt_type": st_type,
                    "basis": bas,
                    "scale": detect_scale(full_txt),
                    "text": full_txt,
                    "rows": word_rows,
                }

            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                ocr_pages_payload = list(pool.map(_extract_full, full_jobs))

        if self.save_artifacts:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(
                json.dumps(
                    {
                        "ticker": self.ticker,
                        "file_name": self.filename,
                        "sha256": self.sha256,
                        "tesseract_version": str(pytesseract.get_tesseract_version()),
                        "ocr_pages": ocr_pages_payload,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        return self._parse_cached_ocr({"ocr_pages": ocr_pages_payload}, fiscal_year, period_end_date)

    def _parse_cached_ocr(self, cached: Dict[str, Any], fiscal_year: int, period_end_date: str) -> List[ExtractedStatement]:
        grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for p in cached.get("ocr_pages", []):
            key = (p["basis"], p["stmt_type"])
            raw_rows = p.get("rows")
            if raw_rows:
                rows = [[(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])) for w in r] for r in raw_rows]
            else:
                rows = _ocr_text_to_synthetic_rows(p["text"])
            if key not in grouped:
                grouped[key] = {"scale": p.get("scale", 1000.0), "pages": [(p["page_number"], rows)]}
            else:
                grouped[key]["pages"].append((p["page_number"], rows))

        results: List[ExtractedStatement] = []
        for (basis, stmt_type), info in grouped.items():
            stmts = extract_statement_pages_from_rows(
                pages_rows=info["pages"],
                stmt_type=stmt_type,
                basis=basis,
                default_current_yr=fiscal_year,
                period_end_date=period_end_date,
                reporting_scale=info["scale"],
                source_file=self.filename,
                source_sha256=self.sha256,
                ticker=self.ticker,
                extraction_method="TESSERACT_OCR_V5",
                sector_code=self.sector_code,
                source_fiscal_year=self.source_fiscal_year,
                is_interim=self.is_interim,
                fye_month_hint=self.fye_month_hint,
            )
            results.extend(stmts)
        return results

    def _save_extraction_artifact(self, statements: List[ExtractedStatement]) -> None:
        out_dir = self.ocr_cache_dir / self.ticker
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{Path(self.filename).stem}_extracted.json"
        payload = {
            "ticker": self.ticker,
            "file_name": self.filename,
            "sha256": self.sha256,
            "source_fiscal_year": self.source_fiscal_year,
            "statements_extracted": len(statements),
            "statements": [
                {
                    "fiscal_year": s.fiscal_year,
                    "source_fiscal_year": s.source_fiscal_year,
                    "period_end_date": s.period_end_date,
                    "basis": s.basis,
                    "statement_type": s.statement_type,
                    "reporting_scale": s.reporting_scale,
                    "reported_unit": s.reported_unit,
                    "extraction_method": s.extraction_method,
                    "is_comparative_column": s.is_comparative_column,
                    "page_numbers": s.page_numbers,
                    "validation_status": s.validation_status,
                    "confidence_score": s.confidence_score,
                    "validation_errors": s.validation_errors,
                    "audit_notes": s.audit_notes,
                    "line_items": [
                        {
                            "concept_code": li.concept_code,
                            "raw_label": li.raw_label,
                            "raw_value_text": li.raw_value_text,
                            "reported_value": li.reported_value,
                            "proposed_value": li.proposed_value,
                            "correction_reason": li.correction_reason,
                            "verification_evidence": li.verification_evidence,
                            "normalized_value_pkr": li.reported_value * (1.0 if li.concept_code in ("eps_basic", "eps_diluted") else s.reporting_scale),
                            "page_number": li.page_number,
                            "note_ref": li.note_ref,
                            "is_comparative": li.is_comparative,
                            "bbox": li.bbox,
                        }
                        for li in s.line_items
                    ],
                }
                for s in statements
            ],
        }
        out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def extract_pdf(
    pdf_path: str,
    ticker: str,
    fye_month_hint: int = 6,
    sector_code: str = "",
    enable_ocr_fallback: bool = True,
) -> List[ExtractedStatement]:
    extractor = PDFExtractor(pdf_path, ticker, fye_month_hint=fye_month_hint, sector_code=sector_code)
    return extractor.extract(enable_ocr_fallback=enable_ocr_fallback)
