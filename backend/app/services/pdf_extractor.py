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
    ("revenue and tariff adjustment", "turnover_net"),
    ("revenue - net", "turnover_net"),
    ("revenue- net", "turnover_net"),
    ("revenue-net", "turnover_net"),
    ("revenue from contracts", "turnover_net"),
    ("cost of products sold", "cost_of_sales"),
    ("cost of sales", "cost_of_sales"),
    ("cost of goods sold", "cost_of_sales"),
    ("cost of revenue", "cost_of_sales"),
    ("cost of services", "cost_of_sales"),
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
    ("gross (loss) / profit", "gross_profit"),
    ("gross profit / (loss)", "gross_profit"),
    ("gross (loss)/profit", "gross_profit"),
    ("gross profit/(loss)", "gross_profit"),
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
    ("operating (loss) / profit", "operating_profit_ebit"),
    ("operating profit / (loss)", "operating_profit_ebit"),
    ("operating (loss)/profit", "operating_profit_ebit"),
    ("operating profit/(loss)", "operating_profit_ebit"),
    ("operating profit", "operating_profit_ebit"),
    ("(loss) / profit from operations", "operating_profit_ebit"),
    ("(loss)/profit from operations", "operating_profit_ebit"),
    ("profit / (loss) from operations", "operating_profit_ebit"),
    ("profit/(loss) from operations", "operating_profit_ebit"),
    ("profit from operations", "operating_profit_ebit"),
    ("operating income", "operating_profit_ebit"),
    ("operating loss", "operating_profit_ebit"),
    ("profit before provisions", "operating_profit_ebit"),
    ("finance cost", "finance_cost"),
    ("finance charges", "finance_cost"),
    ("financial charges", "finance_cost"),
    # Equity-method associate / JV share (must be tracked separately from core operating profit & taxation)
    ("share of profit - joint ventures and associates", "share_of_profit_associates"),
    ("share of profit – joint ventures and associates", "share_of_profit_associates"),
    ("share of profit from associates and joint ventures", "share_of_profit_associates"),
    ("share of profit of associates and joint ventures", "share_of_profit_associates"),
    ("share of profit/(loss) of associates", "share_of_profit_associates"),
    ("share of profit / (loss) of associates", "share_of_profit_associates"),
    ("share of (loss) / profit in associate", "share_of_profit_associates"),
    ("share of profit / (loss) in associate", "share_of_profit_associates"),
    ("share of profit/(loss) of associate", "share_of_profit_associates"),
    ("share of profit of associates", "share_of_profit_associates"),
    ("share of profit from associates", "share_of_profit_associates"),
    ("share of profit of associate", "share_of_profit_associates"),
    ("share of profit from associate", "share_of_profit_associates"),
    ("share of profit in associate", "share_of_profit_associates"),
    ("share of loss in associate", "share_of_profit_associates"),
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
    ("(loss) / profit before levies and income tax", "profit_before_levy_and_tax"),
    ("(loss)/profit before levies and income tax", "profit_before_levy_and_tax"),
    ("(loss) / profit before levy and income tax", "profit_before_levy_and_tax"),
    ("(loss)/profit before levy and income tax", "profit_before_levy_and_tax"),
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
    ("final tax", "levy_final_tax"),
    ("levies", "levy_final_tax"),
    ("levy", "levy_final_tax"),
    # Standard PBT
    ("(loss) / profit before taxation", "profit_before_tax"),
    ("(loss)/profit before taxation", "profit_before_tax"),
    ("(loss) / profit before income tax", "profit_before_tax"),
    ("(loss)/profit before income tax", "profit_before_tax"),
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
    # IFRS 5 Discontinued Operations & Post-Tax Non-Refinery Operations (must precede profit_after_tax)
    ("profit / (loss) after taxation from discontinued operations", "profit_discontinued_operations"),
    ("profit/(loss) after taxation from discontinued operations", "profit_discontinued_operations"),
    ("profit after taxation from discontinued operations", "profit_discontinued_operations"),
    ("loss after taxation from discontinued operations", "profit_discontinued_operations"),
    ("profit after tax from discontinued operations", "profit_discontinued_operations"),
    ("loss after tax from discontinued operations", "profit_discontinued_operations"),
    ("profit / (loss) for the year from discontinued operations", "profit_discontinued_operations"),
    ("profit/(loss) for the year from discontinued operations", "profit_discontinued_operations"),
    ("(loss) / profit for the year from discontinued operations", "profit_discontinued_operations"),
    ("(loss)/profit for the year from discontinued operations", "profit_discontinued_operations"),
    ("loss for the year from discontinued operations", "profit_discontinued_operations"),
    ("profit for the year from discontinued operations", "profit_discontinued_operations"),
    ("profit / (loss) for the period from discontinued operations", "profit_discontinued_operations"),
    ("profit/(loss) for the period from discontinued operations", "profit_discontinued_operations"),
    ("loss for the period from discontinued operations", "profit_discontinued_operations"),
    ("profit for the period from discontinued operations", "profit_discontinued_operations"),
    ("profit / (loss) from discontinued operations", "profit_discontinued_operations"),
    ("profit/(loss) from discontinued operations", "profit_discontinued_operations"),
    ("(loss) / profit from discontinued operations", "profit_discontinued_operations"),
    ("(loss)/profit from discontinued operations", "profit_discontinued_operations"),
    ("loss from discontinued operations", "profit_discontinued_operations"),
    ("profit from discontinued operations", "profit_discontinued_operations"),
    ("income from non-refinery operations", "post_tax_non_refinery_income"),
    ("(loss)/profit for the year from non-refinery operations", "post_tax_non_refinery_income"),
    ("(loss) / profit for the year from non-refinery operations", "post_tax_non_refinery_income"),
    ("profit / (loss) for the year from non-refinery operations", "post_tax_non_refinery_income"),
    # Profit After Tax
    ("(loss) / profit after taxation", "profit_after_tax"),
    ("(loss)/profit after taxation", "profit_after_tax"),
    ("(loss) / profit after income tax", "profit_after_tax"),
    ("(loss)/profit after income tax", "profit_after_tax"),
    ("(loss) / profit after tax", "profit_after_tax"),
    ("(loss)/profit after tax", "profit_after_tax"),
    ("(loss) / profit for the year", "profit_after_tax"),
    ("(loss)/profit for the year", "profit_after_tax"),
    ("(loss) / profit for the period", "profit_after_tax"),
    ("(loss)/profit for the period", "profit_after_tax"),
    ("profit/(loss) after taxation", "profit_after_tax"),
    ("profit / (loss) after taxation", "profit_after_tax"),
    ("profit after taxation", "profit_after_tax"),
    ("loss after taxation", "profit_after_tax"),
    ("profit after income taxes", "profit_after_tax"),
    ("profit after income tax", "profit_after_tax"),
    ("loss after income tax", "profit_after_tax"),
    ("profit / (loss) after income tax", "profit_after_tax"),
    ("profit/(loss) after income tax", "profit_after_tax"),
    ("profit after tax", "profit_after_tax"),
    ("loss after tax", "profit_after_tax"),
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
    # EPS (combined basic-and-diluted MUST precede standalone diluted!)
    ("basic and diluted earnings per share", "eps_basic"),
    ("basic / diluted earnings per share", "eps_basic"),
    ("basic and diluted (loss) / earnings per share", "eps_basic"),
    ("earnings per share - basic and diluted", "eps_basic"),
    ("earnings / (loss) per share - basic and diluted", "eps_basic"),
    ("earnings per share - diluted", "eps_diluted"),
    ("diluted earnings per share", "eps_diluted"),
    ("earnings per share - basic", "eps_basic"),
    ("basic earnings per share", "eps_basic"),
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
    ("total equity & liabilities", "total_equity_and_liabilities"),
    ("total shareholders' equity and liabilities", "total_equity_and_liabilities"),
    ("total liabilities and equity", "total_equity_and_liabilities"),
    ("equity and liabilities", None),
    ("equity & liabilities", None),
    ("shareholders' equity", "total_equity_header"),
    ("total shareholders' equity", "total_equity"),
    ("share capital and reserves", "total_equity_header"),
    ("issued, subscribed and paid-up capital", "share_capital"),
    ("issued, subscribed and paid up capital", "share_capital"),
    ("share capital", "share_capital"),
    ("unappropriated profit", "retained_earnings"),
    ("accumulated loss", "retained_earnings"),
    ("revenue reserves", "revenue_reserves"),
    ("share of revaluation reserve", "revaluation_reserve"),
    ("share in revaluation reserve", "revaluation_reserve"),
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
    ("fixed capital expenditure", "capex"),
    ("capital expenditure incurred", "capex"),
    ("capital expenditure", "capex"),
    ("purchases of property, plant and equipment", "capex"),
    ("purchases of property and equipment", "capex"),
    ("purchase of property, plant and equipment", "capex"),
    ("purchase of property and equipment", "capex"),
    ("property, plant and equipment purchased", "capex"),
    ("payments for property, plant and equipment", "capex"),
    ("payment for property, plant and equipment", "capex"),
    ("payments for property and equipment", "capex"),
    ("additions to property, plant and equipment", "capex"),
    ("additions in property, plant and equipment", "capex"),
    ("additions to property and equipment", "capex"),
    ("additions in property and equipment", "capex"),
    ("acquisition of property, plant and equipment", "capex"),
    ("acquisition of property and equipment", "capex"),
    ("expenditure on property, plant and equipment", "capex"),
    ("purchase of operating fixed assets", "capex"),
    ("purchases of operating fixed assets", "capex"),
    ("payments for operating fixed assets", "capex"),
    ("additions to operating fixed assets", "capex"),
    ("additions in operating fixed assets", "capex"),
    ("acquisition of operating fixed assets", "capex"),
    ("purchase of fixed assets", "capex"),
    ("purchases of fixed assets", "capex"),
    ("additions to fixed assets", "capex"),
    ("additions in fixed assets", "capex"),
    ("acquisition of fixed assets", "capex"),
    ("additions to capital work in progress", "capex"),
    ("additions in capital work in progress", "capex"),
    ("additions to capital work-in-progress", "capex"),
    ("additions in capital work-in-progress", "capex"),
    ("expenditure on capital work in progress", "capex"),
    ("expenditure on capital work-in-progress", "capex"),
    ("capital work in progress", "capex"),
    ("capital work-in-progress", "capex"),
    ("purchase / development of intangible", "capex"),
    ("purchase/development of intangible", "capex"),
    ("development of intangible", "capex"),
    ("purchases of intangible assets", "capex"),
    ("purchases of intangibles", "capex"),
    ("purchase of intangible assets", "capex"),
    ("purchase of intangibles", "capex"),
    ("payments for intangible assets", "capex"),
    ("payments for intangible asset", "capex"),
    ("acquisition of intangible assets", "capex"),
    ("acquisition of intangibles", "capex"),
    ("additions to intangible assets", "capex"),
    ("additions in intangible assets", "capex"),
    ("additions to intangibles", "capex"),
    ("additions in intangibles", "capex"),
    # E&P upstream Investing CapEx (guarded strictly to cf_section == INVESTING & cash outflow < 0)
    ("additions to development and production", "capex"),
    ("additions to exploration and evaluation", "capex"),
    ("expenditure on development and production", "capex"),
    ("expenditure on exploration and evaluation", "capex"),
    ("development and production expenditure", "capex"),
    ("exploration and evaluation expenditure", "capex"),
    ("development and production assets", "capex"),
    ("exploration and evaluation assets", "capex"),
    ("oil and gas properties", "capex"),
    ("property, plant and equipment", "capex"),
    ("operating fixed assets", "capex"),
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
    ("amortisation of decommissioning assets", "depreciation_amortisation"),
    ("amortization of decommissioning assets", "depreciation_amortisation"),
    ("amortisation of d&p assets", "depreciation_amortisation"),
    ("amortization of d&p assets", "depreciation_amortisation"),
    ("depreciation of roua", "depreciation_amortisation"),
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
    ("net increase in cash and cash equivalent", "net_change_in_cash"),
    ("net decrease in cash and cash equivalent", "net_change_in_cash"),
    ("net (decrease) in cash and cash equivalents", "net_change_in_cash"),
    ("net increase / (decrease) in cash", "net_change_in_cash"),
    ("net (decrease) / increase in cash", "net_change_in_cash"),
    ("net increase / (decrease) cash", "net_change_in_cash"),
    ("net (decrease) / increase cash", "net_change_in_cash"),
    ("net change in cash and cash equivalents", "net_change_in_cash"),
    ("(decrease) / increase in cash and cash equivalents", "net_change_in_cash"),
    ("increase / (decrease) in cash and cash equivalents", "net_change_in_cash"),
    ("increase in cash and cash equivalents", "net_change_in_cash"),
    ("decrease in cash and cash equivalents", "net_change_in_cash"),
    ("decrase in cash and cash equivalents", "net_change_in_cash"),
    ("effect of exchange rate changes", "fx_effect_on_cash"),
    ("effect of movements in exchange rate", "fx_effect_on_cash"),
    ("effect of foreign exchange", "fx_effect_on_cash"),
    ("exchange (loss) / gain on cash", "fx_effect_on_cash"),
    ("(exchange loss) / gain on cash", "fx_effect_on_cash"),
    ("exchange gain / (loss) on cash", "fx_effect_on_cash"),
    ("currency translation differences on cash", "fx_effect_on_cash"),
    ("net foreign exchange differences", "fx_effect_on_cash"),
    ("net foreign exchange difference", "fx_effect_on_cash"),
    ("foreign exchange differences on cash", "fx_effect_on_cash"),
    ("foreign exchange difference on cash", "fx_effect_on_cash"),
    ("cash and cash equivalents acquired", "cash_transfer_merger"),
    ("cash and cash equivalents transferred", "cash_transfer_merger"),
    ("acquisition of cash and cash equivalents", "cash_transfer_merger"),
    ("cash and bank balances transferred", "cash_transfer_merger"),
    ("cash and bank balances acquired", "cash_transfer_merger"),
    ("cash acquired pursuant to", "cash_transfer_merger"),
    ("cash acquired on", "cash_transfer_merger"),
    ("cash acquired through", "cash_transfer_merger"),
    ("cash and cash equivalents disposed", "cash_transfer_merger"),
    ("cash disposed on", "cash_transfer_merger"),
    ("adjustment of initial application of", "cash_transfer_merger"),
    ("restatement of opening cash", "cash_transfer_merger"),
    ("cash and cash equivalents of", "cash_transfer_merger"),
    ("cash and cash equivalents at the beginning", "cash_beginning"),
    ("cash and cash equivalents at beginning", "cash_beginning"),
    ("cash and cash equivalents at start", "cash_beginning"),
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
    value_origin: str = "REPORTED"  # REPORTED, DERIVED, REPAIRED, UNVERIFIED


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

_CUSTOM_LIGATURE_FT_RE = re.compile(r"(?<=[A-Za-z])[\u014c\u014d](?=[A-Za-z])")


def _nfkc(text: str) -> str:
    s = unicodedata.normalize("NFKC", text or "")
    if "\u019f" in s:
        s = s.replace("\u019f", "ti")
    if "\u014c" in s or "\u014d" in s:
        s = _CUSTOM_LIGATURE_FT_RE.sub("ft", s)
    return s


def _build_derived_evidence(
    formula: str,
    components: List[Dict[str, Any]],
    source_section: Optional[str] = None,
) -> str:
    """Serialize compact machine-auditable provenance JSON for every DERIVED line item."""
    payload: Dict[str, Any] = {
        "origin": "DERIVED",
        "formula": formula,
        "components": components,
    }
    if source_section:
        payload["source_section"] = source_section
    return json.dumps(payload, ensure_ascii=False)


def _shift_iso_date_years(date_str: str, delta_years: int) -> str:
    """Shift an ISO YYYY-MM-DD date by delta_years, preserving month-end clamping (e.g. Feb 29 -> Feb 28)."""
    m = re.match(r"^(20\d{2})-(\d{2})-(\d{2})$", (date_str or "").strip())
    if not m:
        return date_str
    yr, mo, dy = int(m.group(1)) + delta_years, int(m.group(2)), int(m.group(3))
    max_d = calendar.monthrange(yr, mo)[1]
    return f"{yr:04d}-{mo:02d}-{min(dy, max_d):02d}"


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
    r"(?:rs\.?|pkr|rupees?|amount)\s*(?:in\s+)?['\"‘’]?\s*(?:th[ao]usands?\b|'000'?|‘000’?|000s\b|\('?000\)|000\b|[oO0]{3}s?\b)"
    r"|(?<![\d,])(?:'000'?|‘000’?|000s\b|\('?000\)|\bth[ao]usands?\b)",
    re.IGNORECASE,
)
_SCALE_MILLION_HEADER_RE = re.compile(
    r"(?:rs\.?|pkr|rupees?)\s+in\s+['\"‘’]?\s*millions?\b|\(\s*(?:rs\.?|pkr|rupees?)\s+in\s+mn\.?\s*\)",
    re.IGNORECASE,
)
_SCALE_EXACT_RE = re.compile(
    r"\(in\s+rupees\)|amount\s+in\s+rupees|\brupees\s+rupees\b|\(rupees\)|-{3,}\s*\(?rupees\)?\s*-{3,}|\brupees\s*-{4,}|-{4,}\s*rupees\b",
    re.IGNORECASE,
)


def detect_scale(text: str) -> float:
    """
    Detect reporting multiplier from full-page text.
    Scans the entire normalized page (not just head/tail windows, since 2-up spreads
    and mid-page statement headers often place 'Rupees in 000' past offset 1600) and
    prioritizes explicit thousands over incidental 'Rupees' EPS sub-headers while
    preventing numeric values like (500,000) or prose like 'Rs. 73 million' from false-matching.
    """
    norm = _nfkc(text).replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    head = re.sub(r"\s+", " ", norm)

    if _SCALE_THOUSAND_RE.search(head):
        return 1_000.0
    if _SCALE_MILLION_HEADER_RE.search(head):
        return 1_000_000.0
    if _SCALE_EXACT_RE.search(head):
        return 1.0
    if re.search(r"\b(?:rupees|pkr)\b", head, re.IGNORECASE):
        return 1.0
    # If no explicit '000 / thousand / million header is present, >=4 ten-digit comma-formatted
    # figures (>= 1,000,000,000) unambiguously indicate exact Rupees (1.0), not thousands (trillions)!
    if len(re.findall(r"(?<!\d)\d{1,3},\d{3},\d{3},\d{3}(?!\d)", head)) >= 4:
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
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "septemeber": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_DATE_PATTERNS = [
    re.compile(r"(?:as\s+at|for\s+the\s+(?:year|period|nine\s+months?|six\s+months?|three\s+months?|half\s+year|quarter)\s+ended|ended)\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+),?\s+(20\d{2})", re.IGNORECASE),
    re.compile(r"(?:as\s+at|for\s+the\s+(?:year|period|nine\s+months?|six\s+months?|three\s+months?|half\s+year|quarter)\s+ended|ended)\s+([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})", re.IGNORECASE),
    re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+(june|december|march|september),?\s+(20\d{2})", re.IGNORECASE),
    re.compile(r"(june|december|march|september)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d{2})", re.IGNORECASE),
]

_APPROVAL_DATE_CTX_RE = re.compile(
    r"(?:authori[sz]ed\s+for\s+issue|approved\s+by|board\s+of\s+directors|meeting\s+held\s+on|report\s+dated|audit\s+report|dated\s*:|karachi\s*:|lahore\s*:|islamabad\s*:|rawalpindi\s*:|signed\s+on)",
    re.IGNORECASE,
)


def parse_period_end(text: str, fye_month_hint: int = 6, is_interim: bool = False) -> Optional[Tuple[int, str]]:
    """
    Extract reporting period-end date from statement text while ignoring Board approval /
    auditor signature dates (e.g. 'authorized for issue on September 20, 2024').
    """
    scan_blob = re.sub(r"\s+", " ", _nfkc(text))
    # Ranked candidates: (is_month_end, matches_fye_hint, explicit_stmt_anchor, iso_date, yr)
    candidates: List[Tuple[int, int, int, str, int]] = []
    for idx, pat in enumerate(_DATE_PATTERNS):
        for m in pat.finditer(scan_blob):
            ctx_before = scan_blob[max(0, m.start() - 100):m.start()]
            if _APPROVAL_DATE_CTX_RE.search(ctx_before):
                continue
            if idx in (0, 2):
                day = int(m.group(1))
                mon = _MONTH_MAP.get(m.group(2).lower(), 0)
                yr = int(m.group(3))
            else:
                mon = _MONTH_MAP.get(m.group(1).lower(), 0)
                day = int(m.group(2))
                yr = int(m.group(3))
            if not (2015 <= yr <= 2027 and 1 <= mon <= 12):
                continue
            max_day = calendar.monthrange(yr, mon)[1]
            if not (1 <= day <= max_day):
                continue
            is_month_end = 1 if day >= max_day - 1 else 0
            # Financial statement period ends in Pakistan are month-end dates; reject mid-month board/signing dates
            if not is_month_end:
                continue
            explicit_anchor = 1 if idx in (0, 1) else 0
            matches_fye = 1 if (not is_interim and mon == (fye_month_hint or 6)) else 0
            iso = f"{yr}-{mon:02d}-{day:02d}"
            candidates.append((is_month_end, matches_fye, explicit_anchor, iso, yr))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (x[0], x[1], x[2], x[3]), reverse=True)
    best = candidates[0]
    return best[4], best[3]


def extract_period_end_from_filename(filename: str) -> Optional[str]:
    """Extract YYYY-MM-DD month-end period date from PSX quarterly/interim filenames when explicitly encoded."""
    fn = filename.replace("Marach", "March").replace("marach", "march")

    def _valid_period_end(yr: int, mo: int, dy: int) -> Optional[str]:
        if not (2015 <= yr <= 2027 and 1 <= mo <= 12):
            return None
        max_d = calendar.monthrange(yr, mo)[1]
        if not (1 <= dy <= max_d):
            return None
        # Reject mid-month / non-month-end PSX transmission/board-meeting dates (e.g. 2021-03-04, 2025-02-27) so PDF header wins
        if dy < max_d:
            return None
        return f"{yr}-{mo:02d}-{dy:02d}"

    m_iso = re.search(r"(20[12]\d)[-_](\d{2})[-_](\d{2})", fn)
    if m_iso:
        res = _valid_period_end(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        if res:
            return res
    m_dmy = re.search(r"(?<!\d)(\d{2})[-_](\d{2})[-_](20[12]\d)(?!\d)", fn)
    if m_dmy:
        res = _valid_period_end(int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1)))
        if res:
            return res
    m_mdy = re.search(
        r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)[-_,\s]+(\d{1,2})(?:st|nd|rd|th)?[-_,\s]+(20[12]\d)",
        fn,
        re.IGNORECASE,
    )
    if m_mdy:
        mo = _MONTH_MAP.get(m_mdy.group(1).lower(), 0)
        res = _valid_period_end(int(m_mdy.group(3)), mo, int(m_mdy.group(2)))
        if res:
            return res
    m_dmy_txt = re.search(
        r"(\d{1,2})(?:st|nd|rd|th)?[-_,\s]+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)[-_,\s]+(20[12]\d)",
        fn,
        re.IGNORECASE,
    )
    if m_dmy_txt:
        mo = _MONTH_MAP.get(m_dmy_txt.group(2).lower(), 0)
        res = _valid_period_end(int(m_dmy_txt.group(3)), mo, int(m_dmy_txt.group(1)))
        if res:
            return res
    return None


def extract_fy_from_filename(filename: str) -> Optional[int]:
    """Extract fiscal year strictly in [2015, 2027], never matching hex hashes or typo years (e.g. _1560, _1772, 2925)."""
    m = re.search(r"(?:FY|_|-)((?:201\d|202[0-7]))(?![0-9a-fA-F])", filename, re.IGNORECASE)
    if m:
        return int(m.group(1))
    m2 = re.search(r"(?<![0-9a-fA-F])((?:201\d|202[0-7]))(?![0-9a-fA-F])", filename)
    return int(m2.group(1)) if m2 else None


def _is_garbled_text(text: str) -> bool:
    """Detect broken PDF font CMap encodings (e.g. '/RQJ terP', '6KDre') or corrupted embedded OCR layers (e.g. '(e3e)', '61!L')."""
    if not text or len(text.strip()) < 60:
        return False
    tokens = re.findall(r"\S+", text)
    if len(tokens) < 15:
        return False
    garbled = 0
    ocr_num_corrupt = 0
    for tok in tokens[:600]:
        if re.search(r"[A-Za-z][\\|][A-Za-z]|[a-z][A-Z]{2,}[a-z]|\d[A-Z][a-z]{2,}", tok):
            garbled += 1
        elif tok.startswith("/") and len(tok) >= 4 and re.search(r"[A-Z]{2,}", tok):
            garbled += 1
        elif re.search(r"\d[,.\s]*[!|]\w|\(\s*[a-z]\d[a-z]\s*\)|\d[se]\s*,\s*\d|\d{2,}![A-Za-z]|\d,\d*[a-zA-Z!|]\d", tok):
            garbled += 1
            ocr_num_corrupt += 1
        elif re.search(r"[a-z]{2}[A-Z]{3,}[a-z],[A-Z]", tok):
            garbled += 1
            ocr_num_corrupt += 1
    if ocr_num_corrupt >= 2:
        return True
    return (garbled / min(len(tokens), 600)) > 0.04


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
        # Ignore 90-degree rotated vertical margin running headers (e.g. PRL 'HALF YEARLY REPORT DECEMBER 31, 2022')
        # Require len>=4 and height>=15pt so normal 2-3 letter horizontal words ('at', 'of', 'to', 'in') are never dropped!
        if len(text) >= 4 and (y1 - y0) >= 15.0 and (y1 - y0) > max(x1 - x0, 1.0) * 1.45:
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


def _normalize_basis_text(text: str) -> str:
    """Normalize hyphenated 'un-consolidated' variants before consolidation-scope checks."""
    return re.sub(r"\bun\s*[-–—]\s*consolidated\b", "unconsolidated", text)


def detect_statement_header(visual_top_text: str, full_page_text: Optional[str] = None) -> Tuple[Optional[str], str]:
    """
    Determine whether a page (or half-spread) is a primary financial statement (BS, PL, CF)
    and its consolidation basis (CONSOLIDATED / UNCONSOLIDATED).
    """
    tl = _normalize_basis_text(re.sub(r"\s+", " ", _nfkc(visual_top_text)).lower())

    exclusions = [
        "notes to the", "note to the", "notes to and forming", "independent auditor",
        "auditors' report", "auditor's report", "horizontal analysis", "vertical analysis",
        "six years", "ten years", "key financial", "financial highlights", "at a glance",
        "statement of value added", "pattern of shareholding", "table of contents",
        "directors' report", "chairperson", "chairman's review",
        "quarterly analysis", "ratio analysis", "dupont", "graphical",
        "analysis of statement", "profit and loss summary", "summary of statement",
        "financial summary", "balance sheet summary", "statement of changes in equity",
        "operating segment", "segment information", "segment results",
        "reportable segment", "segment wise", "segment-wise",
    ]
    # Guard against decorative sidebar navigation tabs mentioning "Independent Auditor's Report"
    # or "Statement of Changes in Equity" on actual primary statement pages (e.g. MARI FY2026)
    fl_check = _normalize_basis_text(re.sub(r"\s+", " ", _nfkc(full_page_text)).lower()) if full_page_text else tl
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

    # When sidebar navigation tabs list multiple statement titles on the same page (e.g. MARI FY2026),
    # prefer the date-anchored statement title or strong body anchors over bare title substring order.
    fl_for_disambig = _normalize_basis_text(re.sub(r"\s+", " ", _nfkc(full_page_text)).lower()) if full_page_text else tl
    title_hits = [
        st_code
        for st_code, kws in (
            ("BS", ("statement of financial position", "balance sheet")),
            ("PL", ("statement of profit or loss", "profit and loss account", "income statement", "statement of income")),
            ("CF", ("statement of cash flows", "cash flow statement")),
        )
        if any(k in tl for k in kws)
    ]
    if len(title_hits) >= 2:
        if re.search(r"statement of cash flows\s+for\s+the\s+(?:year|period|three|six|nine)", fl_for_disambig) or "cash flows from operating activities" in fl_for_disambig or "cash flow from operating activities" in fl_for_disambig:
            if "consolidated statement of cash flows" in fl_for_disambig or "these consolidated financial statements" in fl_for_disambig:
                basis = "CONSOLIDATED"
            elif "unconsolidated" in fl_for_disambig or "these financial statements" in fl_for_disambig:
                basis = "UNCONSOLIDATED"
            return "CF", basis
        if re.search(r"statement of profit or loss\s+(?:and\s+other\s+comprehensive\s+income\s+)?for\s+the\s+(?:year|period|three|six|nine)", fl_for_disambig) or (("cost of sales" in fl_for_disambig or "gross profit" in fl_for_disambig or "net sales" in fl_for_disambig) and "profit before" in fl_for_disambig):
            if "consolidated statement of profit" in fl_for_disambig or "these consolidated financial statements" in fl_for_disambig:
                basis = "CONSOLIDATED"
            elif "unconsolidated" in fl_for_disambig or "these financial statements" in fl_for_disambig:
                basis = "UNCONSOLIDATED"
            return "PL", basis
        if re.search(r"statement of financial position\s+as\s+at", fl_for_disambig) or "total assets" in fl_for_disambig or "non-current assets" in fl_for_disambig:
            if "consolidated statement of financial position" in fl_for_disambig or "these consolidated financial statements" in fl_for_disambig:
                basis = "CONSOLIDATED"
            elif "unconsolidated" in fl_for_disambig or "these financial statements" in fl_for_disambig:
                basis = "UNCONSOLIDATED"
            return "BS", basis

    if any(k in tl for k in ["statement of financial position", "balance sheet"]):
        return "BS", basis
    if any(k in tl for k in ["statement of profit or loss", "profit and loss account", "income statement", "statement of income"]):
        if "other comprehensive income" in tl and "profit or loss" not in tl and "profit and loss" not in tl:
            return None, basis
        return "PL", basis
    if any(k in tl for k in ["statement of cash flows", "cash flow statement"]):
        return "CF", basis

    # Fallback on full-page text when statement banner renders at the bottom of the PDF stream (e.g. PSO, MARI)
    if full_page_text:
        fl = _normalize_basis_text(re.sub(r"\s+", " ", _nfkc(full_page_text)).lower())
        has_fl_stmt_date_title = bool(
            re.search(
                r"(?:statement of financial position\s+as\s+at|statement of profit or loss\s+(?:and\s+other\s+comprehensive\s+income\s+)?for\s+the\s+(?:year|period|three|six|nine)|statement of cash flows\s+for\s+the\s+(?:year|period|three|six|nine))",
                fl,
            )
        )
        fl_exclusions = [
            ex for ex in exclusions
            if not (has_fl_stmt_date_title and not is_actual_audit_opinion and ex in sidebar_safe)
        ]
        if any(ex in fl for ex in fl_exclusions):
            return None, "UNCONSOLIDATED"
        if re.match(r"^\s*\d{1,2}\s+[A-Z\s]{5,}\b", _nfkc(full_page_text).strip()):
            return None, "UNCONSOLIDATED"
        if "unconsolidated" in fl or "separate financial" in fl:
            basis = "UNCONSOLIDATED"
        elif "these consolidated financial statements" in fl or "consolidated statement of" in fl:
            basis = "CONSOLIDATED"
        elif "these financial statements" in fl and "consolidated" not in fl[:500]:
            basis = "UNCONSOLIDATED"
        elif "consolidated" in fl:
            basis = "CONSOLIDATED"
        # Check CF before BS when cash flows from operating activities is present (avoids sidebar BS title hijacking CF)
        if any(k in fl for k in ["statement of cash flows", "cash flow statement"]) and ("cash flows from operating activities" in fl or "cash flow from operating activities" in fl):
            return "CF", basis
        if any(k in fl for k in ["statement of financial position", "balance sheet"]) and ("total assets" in fl or "non-current assets" in fl or "equity and liabilities" in fl or "net assets" in fl):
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
    fl = _normalize_basis_text(re.sub(r"\s+", " ", _nfkc(full_text)).lower())
    if any(ex in fl for ex in [
        "notes to the", "notes to and forming", "independent auditor", "auditors' report",
        "horizontal analysis", "vertical analysis", "financial highlights", "statement of changes in equity",
        "six years", "ten years", "dupont", "table of contents", "balance as on", "balance as at",
        "operating segment", "segment information", "segment results",
        "reportable segment", "segment wise", "segment-wise",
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


def _map_label(
    label: str,
    stmt_type: str,
    bs_section: Optional[str] = None,
    allow_header: bool = False,
    cf_section: Optional[str] = None,
) -> Optional[str]:
    norm = re.sub(r"\s+", " ", _nfkc(label).lower()).strip()
    norm = re.sub(r"^\d+(?:\.\d+)*\s+", "", norm)
    norm = norm.strip(" .:-–—•")
    if not norm or len(norm) < 3:
        return None

    # Exact-only PL alias ("sales" alone, never matching "cost of sales" or "sales tax")
    if stmt_type == "PL" and norm == "sales":
        return "turnover_net"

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
        norm_cf = re.sub(r"\s*[–—-]\s*(?=at\s+(?:the\s+)?(?:beginning|end|start))", " ", norm_cf)
        norm_cf = re.sub(r"\bnvesting\b", "investing", norm_cf)
        norm_cf = re.sub(r"\s*&\s*", " and ", norm_cf)
        norm_cf = (
            norm_cf.replace("utlilised", "used")
            .replace("utilised", "used")
            .replace("utilized", "used")
            .replace("properly", "property")
            .replace("cashflows", "cash flows")
            .replace("opearting", "operating")
            .replace("activites", "activities")
        )
        norm_cf = re.sub(r"\s+", " ", norm_cf).strip()
        if "continued operations" not in norm_cf and "discontinued operations" not in norm_cf:
            if (
                re.search(r"\bnet\s+cash\b.*\boperating\s+activit", norm_cf)
                or re.search(r"\bnet\s+cash\b.*\boperating\s*$", norm_cf)
                or re.match(
                    r"^cash\s+(?:generated\s+from|used\s+in|inflows?\s+from|outflows?\s+from|flows?\s+from)\s+operating\s+activit",
                    norm_cf,
                )
            ):
                # Never match a bare section header or customer receipts line
                if not any(b in norm_cf for b in ("receipts from", "paid to", "rupees", "rs.", "operating profit", "operating asset", "operating fixed", "operating lease")):
                    return "net_cash_cfo"
            if re.search(r"\bnet\s+cash\b.*\binvesting\s+activit", norm_cf) or re.match(
                r"^cash\s+(?:generated\s+from|used\s+in|inflows?\s+from|outflows?\s+from)\s+investing\s+activit",
                norm_cf,
            ):
                return "net_cash_cfi"
            if re.search(r"\bnet\s+cash\b.*\bfinancing\s+activit", norm_cf) or re.match(
                r"^cash\s+(?:generated\s+from|used\s+in|inflows?\s+from|outflows?\s+from)\s+financing\s+activit",
                norm_cf,
            ):
                return "net_cash_cff"
        norm = norm_cf

    def _allowed(code: Optional[str]) -> bool:
        if code is None:
            return True
        if code.endswith("_header") and not allow_header:
            return True  # caller decides whether to ignore _header
        if block_tax_codes and code in ("income_tax", "taxation", "levy_final_tax"):
            return False
        if stmt_type == "PL" and code in ("income_tax", "taxation"):
            if any(bad in norm for bad in ("net of tax", "net of income tax", "share of", "associate", "joint venture", "other comprehensive", "reclassified", "before tax")):
                return False
        if stmt_type == "PL" and code == "levy_final_tax":
            if any(bad in norm for bad in ("trade discount", "sales tax", "excise", "price differential", "duties", "rebate", "commission", "petroleum development")):
                return False
        if stmt_type == "PL" and code == "share_of_profit_associates":
            if "other comprehensive" in norm or "reclassified" in norm:
                return False
        if stmt_type == "PL" and code == "operating_profit_ebit":
            if "net of cost of" in norm:
                return False
        if stmt_type == "PL" and code in ("eps_basic", "eps_diluted"):
            if any(bad in norm for bad in ("except for", "amounts in", "rupees in", "in thousand", "in million")):
                return False
        if stmt_type == "PL" and code == "turnover_net":
            if "cost of" in norm:
                return False
        if stmt_type == "PL" and code == "profit_after_tax":
            if any(bad in norm for bad in ("share of", "equity method", "associate", "joint venture", "other comprehensive", "discontinued", "non-refinery", "statement of profit", "for the year ended", "for the period ended", "for the nine months", "for the half year", "for the quarter")):
                return False
        if stmt_type == "CF" and code == "cash_transfer_merger":
            if "initial application" not in norm and any(bad in norm for bad in ("at beginning", "at the beginning", "at end", "at the end", "at start", "increase", "decrease", "net change", "effect of")):
                return False
        if stmt_type == "CF" and code == "capex":
            if cf_section is not None and cf_section != "INVESTING":
                return False
            if any(
                bad in norm
                for bad in (
                    "proceeds", "disposal", "sale of", "sale proceeds", "written off", "write off", "write-off",
                    "impairment", "revaluation", "depreciation", "amortisation", "amortization", "grant",
                    "gain on", "loss on", "subsidiary", "associate", "investment property", "investment in",
                    "advance", "dividend", "interest", "mark-up", "markup", "lease liability", "lease rental",
                )
            ):
                return False
        if stmt_type == "CF" and code == "depreciation_amortisation":
            if any(
                bad in norm
                for bad in (
                    "accumulated depreciation", "accumulated amortisation", "accumulated amortization",
                    "accumulated depletion", "accumulated impairment", "opening balance", "closing balance",
                    "capitalised", "capitalized", "government grant", "deferred grant", "grant-in-aid", "grant in aid",
                    "grant", "deferred income", "deferred credit", "deferred revenue", "deferred liability",
                    "deferred cost", "deferred employee", "employee benefit", "deferred tax",
                    "transaction cost", "borrowing cost", "financing cost", "arrangement fee", "upfront fee",
                    "gain on sale", "loss on sale", "sale and lease", "long term deposit", "long-term deposit",
                    "rate of", "%", "useful li", "policy", "pakistani rupee", "exchange", "loan",
                    "lease liability", "unwinding", "discount", "amortized cost", "amortised cost",
                    "earning before", "earnings before", "ebitda", "prepayment", "preliminary",
                    "share issue", "right issue", "issue cost", "sukuk", "debenture",
                )
            ):
                return False
        if stmt_type == "CF" and code in ("net_cash_cfo", "net_cash_cfi", "net_cash_cff"):
            if "continued operations" in norm or "discontinued operations" in norm:
                return False
        if stmt_type == "CF" and code == "cash_generated_from_operations":
            if any(bad in norm for bad in ("rupees", "rs.", "pkr", "activities")):
                return False
        if stmt_type == "BS" and bs_section:
            if bs_section in ("EQUITY", "NON_CURRENT_LIABILITIES", "CURRENT_LIABILITIES", "LIABILITIES") and code in _BS_ASSET_CONCEPTS:
                return False
            if bs_section in ("NON_CURRENT_ASSETS", "CURRENT_ASSETS", "ASSETS") and code in _BS_EQUITY_LIAB_CONCEPTS:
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
    r"^(?:\d{1,2})[-/](jan|feb|mar|apr|may|jun|june|jul|july|aug|sep|sept|oct|nov|dec)[-/](\d{2,4})$",
    re.IGNORECASE,
)


def _find_ordered_year_columns_with_row(
    rows: List[List[Tuple[float, float, float, float, str]]],
    max_rows: int = 22,
) -> Tuple[List[Tuple[int, float]], int]:
    """Locate ordered (fiscal_year, x_mid) column headers and the visual row index where they sit."""
    def _extract_years(r: List[Tuple[float, float, float, float, str]]) -> List[Tuple[int, float]]:
        found: List[Tuple[int, float]] = []
        for x0, y0, x1, y1, txt in r:
            clean = _nfkc(txt).strip("(),.:")
            if re.fullmatch(r"20(?:1[5-9]|2[0-7])", clean):
                found.append((int(clean), (x0 + x1) / 2.0))
            else:
                m_my = re.fullmatch(r"(?:jan|feb|mar|apr|may|jun|june|jul|july|aug|sep|sept|oct|nov|dec)[-/\s]?(20(?:1[5-9]|2[0-7]))", clean, re.IGNORECASE)
                if m_my:
                    found.append((int(m_my.group(1)), (x0 + x1) / 2.0))
                else:
                    m_sd = _SHORT_DATE_COL_RE.match(clean)
                    if m_sd:
                        yy = int(m_sd.group(2))
                        yr = (2000 + yy) if yy < 100 else yy
                        if 2015 <= yr <= 2027:
                            found.append((yr, (x0 + x1) / 2.0))
        # Deduplicate double-drawn bold/shadow year tokens occupying the same x-position (<22pt apart)
        found.sort(key=lambda it: it[1])
        deduped: List[Tuple[int, float]] = []
        for yr_i, xm_i in found:
            if deduped and abs(xm_i - deduped[-1][1]) < 22.0:
                continue
            deduped.append((yr_i, xm_i))
        return deduped

    for r_idx, r in enumerate(rows[:max_rows]):
        found = _extract_years(r)
        if len(found) >= 2:
            # Handle split-line 4-column interim headers where the right pair of years sits on the
            # immediately following row (e.g. PPL 9M: 'Quarter ended / Mar 31 / 2025' vs 'Nine months / ended / Mar 31 / 2025')
            if len(found) == 2 and r_idx + 1 < len(rows):
                next_r = rows[r_idx + 1]
                if next_r and abs(next_r[0][1] - r[0][1]) <= 22.0:
                    next_found = _extract_years(next_r)
                    if len(next_found) == 2:
                        xs_cur = [x for _, x in found]
                        xs_nxt = [x for _, x in next_found]
                        if min(xs_nxt) > max(xs_cur) + 20.0 or max(xs_nxt) < min(xs_cur) - 20.0:
                            merged = sorted(found + next_found, key=lambda it: it[1])
                            return merged, r_idx + 1
            return sorted(found, key=lambda it: it[1]), r_idx
    return [], -1


def _find_ordered_year_columns(
    rows: List[List[Tuple[float, float, float, float, str]]],
    max_rows: int = 20,
) -> List[Tuple[int, float]]:
    """Locate ordered (fiscal_year, x_mid) column headers, preserving duplicate-year slots on Q1 BS."""
    ordered, _ = _find_ordered_year_columns_with_row(rows, max_rows=max_rows)
    return ordered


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
    ordered, yr_row_idx = _find_ordered_year_columns_with_row(rows, max_rows=22)
    if not ordered:
        return {}, {"CUR": cur_fy, "PRI": pri_fy}, 300.0, True

    first_num_col_x = min(x for _, x in ordered) - 35.0
    if len(ordered) >= 4 and stmt_type in ("PL", "CF"):
        # Compute midpoint strictly between left 2 columns and right 2 columns
        mid_x = (ordered[1][1] + ordered[2][1]) / 2.0
        # Scan ONLY the column-header rows immediately above/at the year row (NEVER centered statement titles!)
        hdr_start = max(0, yr_row_idx - 5)
        hdr_rows = rows[hdr_start : yr_row_idx + 1]
        x_ytd: List[float] = []
        x_3m: List[float] = []
        for r in hdr_rows:
            row_full_l = " ".join(_nfkc(w[4]).lower() for w in r)
            # Skip full-width statement titles ("FOR THE NINE MONTHS ENDED...", "STATEMENT OF PROFIT...")
            if any(t in row_full_l for t in ("statement of", "profit or loss", "income statement", "for the nine", "for the six", "for the half", "for the period")):
                continue
            # Check left-half vs right-half phrases to catch multi-token labels ("9 months", "6 months", "3 months", "period ended", "quarter ended")
            left_toks = [(w[0], w[2], _nfkc(w[4]).lower()) for w in r if ((w[0] + w[2]) / 2.0) >= max(120.0, first_num_col_x - 85.0) and ((w[0] + w[2]) / 2.0) < mid_x]
            right_toks = [(w[0], w[2], _nfkc(w[4]).lower()) for w in r if ((w[0] + w[2]) / 2.0) >= mid_x]
            for side_mid, side_toks in ((ordered[0][1], left_toks), (ordered[2][1], right_toks)):
                side_str = " ".join(t[2] for t in side_toks)
                if not side_str:
                    continue
                if (
                    any(k in side_str for k in ("nine", "six", "half", "cumul", "period ended", "9 month", "6 month", "9-month", "6-month", "july - mar", "july-mar", "jul - mar", "jul-mar", "july - dec", "july-dec", "jul - dec", "jul-dec"))
                    or re.search(r"\b[69]\s*months?\b", side_str)
                ):
                    x_ytd.append(side_mid)
                elif (
                    any(k in side_str for k in ("three", "quarter", "3 month", "3-month", "jan - mar", "jan-mar", "oct - dec", "oct-dec", "apr - jun", "apr-jun"))
                    or re.search(r"\b3\s*months?\b", side_str)
                ):
                    x_3m.append(side_mid)

        if x_ytd and x_3m:
            pick_right = (sum(x_ytd) / len(x_ytd)) > (sum(x_3m) / len(x_3m))
        elif x_ytd:
            pick_right = (sum(x_ytd) / len(x_ytd)) >= mid_x
        elif x_3m:
            # Only standalone 3M / Quarter header detected -> pick the OPPOSITE side!
            pick_right = (sum(x_3m) / len(x_3m)) < mid_x
        else:
            pick_right = True

        # Numerical cross-check on 4-column PL: cumulative 6M/9M top-line revenue/sales/cost-of-sales
        # is strictly larger (~1.8x-3.2x) than standalone 3M! Overrides header ambiguity/OCR noise.
        if stmt_type == "PL":
            xs_4 = [ordered[0][1], ordered[1][1], ordered[2][1], ordered[3][1]]
            gaps_4 = [xs_4[k + 1] - xs_4[k] for k in range(3) if xs_4[k + 1] - xs_4[k] > 5.0]
            tol_4 = max(24.0, min(42.0, (min(gaps_4) * 0.55) if gaps_4 else 35.0))
            prev_lbl_4 = ""
            for r in rows[yr_row_idx + 1 : yr_row_idx + 20]:
                lbl_4 = " ".join(
                    _nfkc(w[4]).lower() for w in r if ((w[0] + w[2]) / 2.0) < first_num_col_x
                )
                comb_lbl_4 = f"{prev_lbl_4} {lbl_4}".strip()
                prev_lbl_4 = lbl_4 if lbl_4 else prev_lbl_4
                if not any(k in comb_lbl_4 for k in ("sales", "revenue", "turnover", "mark-up", "markup", "profit earned", "cost of sales", "cost of revenue")):
                    continue
                if "tax" in comb_lbl_4 or "discount" in comb_lbl_4:
                    continue
                slot_vals: Dict[int, float] = {}
                for x0, _, x1, _, wt in r:
                    xm = (x0 + x1) / 2.0
                    if xm < first_num_col_x:
                        continue
                    rv, _, _ = parse_number_with_audit(wt)
                    if rv is None:
                        continue
                    ci = min(range(4), key=lambda idx: abs(xs_4[idx] - xm))
                    if abs(xs_4[ci] - xm) <= tol_4 and ci not in slot_vals:
                        slot_vals[ci] = abs(rv)
                if 0 in slot_vals and 2 in slot_vals and slot_vals[0] > 0 and slot_vals[2] > 0:
                    ratio_rl = slot_vals[2] / slot_vals[0]
                    if ratio_rl >= 1.35:
                        pick_right = True
                        break
                    if ratio_rl <= (1.0 / 1.35):
                        pick_right = False
                        break

        pair = ordered[2:4] if pick_right else ordered[:2]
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
        clean_tok = _nfkc(txt).strip().replace("\u2019", "'").replace("\u2018", "'")
        # Never parse unit-scale headers ('000, 000, (000)) as numeric financial values (prevents 0.0 fabrication!)
        if clean_tok in {"000", "'000", "'000'", "(000)", "('000)", "000)", "'000)"}:
            label_tokens.append(txt)
            continue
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
    # Guard: unit-header rows ("Rupees in '000", "Rs. in thousand") never carry financial figures
    if re.search(r"\b(?:rupees|rs\.?|pkr)\s+in\b", label, re.IGNORECASE) and all(t[1] == 0.0 for t in num_tokens):
        return label, {}, note_ref, bbox

    # Guard: when a note reference sits slightly past min_yr_x (creating len(year_cols)+1 numeric tokens), peel it off
    if year_cols and len(num_tokens) == len(year_cols) + 1:
        left_x, left_v, left_txt, _, _ = num_tokens[0]
        min_col_center = min(year_cols.values())
        if re.fullmatch(r"\d{1,2}(?:\.\d{1,2})?", left_txt.strip()) and left_x < min_col_center - 25.0:
            if note_ref is None:
                note_ref = left_txt.strip()
            num_tokens = num_tokens[1:]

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
                    else _shift_iso_date_years(period_end_date, -1)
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

    # Buffers for label-less BS/PL subtotals & multi-line CF D&A / CapEx / Cash-Transfer summing
    equity_subtotals: Dict[Any, List[Tuple[int, float, str, Optional[float], Optional[str], List[float]]]] = {k: [] for k in slot_keys}
    liab_subtotals: Dict[Any, List[Tuple[int, float, str, Optional[float], Optional[str], List[float]]]] = {k: [] for k in slot_keys}
    pl_pre_cos_subtotals: Dict[Any, List[Tuple[int, float, str, Optional[float], Optional[str], List[float]]]] = {k: [] for k in slot_keys}
    pl_tax_subtotals: Dict[Any, List[Tuple[int, float, str, Optional[float], Optional[str], List[float]]]] = {k: [] for k in slot_keys}
    pl_levy_candidates: Dict[Any, List[ExtractedLineItem]] = {k: [] for k in slot_keys}
    bs_hfs_seen: bool = False
    cf_da_candidates: Dict[Any, List[Tuple[bool, ExtractedLineItem]]] = {k: [] for k in slot_keys}
    cf_capex_candidates: Dict[Any, List[Tuple[bool, ExtractedLineItem]]] = {k: [] for k in slot_keys}
    cf_xfer_candidates: Dict[Any, List[ExtractedLineItem]] = {k: [] for k in slot_keys}
    cf_past_cfo_adjustments: bool = False
    cf_section: Optional[str] = "OPERATING" if stmt_type == "CF" else None
    cf_da_subhdr_active: bool = False

    is_bank = sector_code in BANK_SECTOR_CODES
    bs_section: Optional[str] = None
    in_authorized_capital: bool = False
    last_mapped_code: Optional[str] = None
    pl_opex_sum_cur: float = 0.0
    last_pl_label_was_opex: bool = False
    prev_unnumbered_label: str = ""
    pl_in_post_tax_non_refinery: bool = False
    pl_post_tax_non_refinery_rows: Dict[Any, List[Tuple[int, float, str, Optional[float], Optional[str], List[float], str]]] = {k: [] for k in slot_keys}
    pl_in_eps_block: bool = False
    pl_eps_block_rows: Dict[Any, List[Tuple[int, float, str, Optional[float], Optional[str], List[float]]]] = {k: [] for k in slot_keys}

    for pg_num, row, pg_ycols, pg_first_x, pg_tol in all_rows_with_page:
        active_ycols = pg_ycols if (pg_ycols and len(pg_ycols) >= 2) else year_cols
        label, vals_by_yr, note_ref, bbox = _split_row_label_and_numbers(
            row, active_ycols, default_key, first_num_col_x=pg_first_x, col_tol=pg_tol
        )
        label_lower = label.lower()
        norm_hdr = re.sub(r"\s*[-–—]\s*", "-", label_lower).strip()
        norm_hdr_clean = norm_hdr.strip(" .:-–—•|")

        if stmt_type == "CF":
            if not vals_by_yr:
                if "investing activit" in norm_hdr_clean:
                    cf_section = "INVESTING"
                    cf_past_cfo_adjustments = True
                    cf_da_subhdr_active = False
                elif "financing activit" in norm_hdr_clean:
                    cf_section = "FINANCING"
                    cf_past_cfo_adjustments = True
                    cf_da_subhdr_active = False
                elif "operating activit" in norm_hdr_clean:
                    cf_section = "OPERATING"
                    cf_da_subhdr_active = False
                elif re.search(r"depreciation\s*(?:/|&|and)?\s*(?:amorti[sz]ation)?\s*(?:on|of)\s*:?$", norm_hdr_clean):
                    cf_da_subhdr_active = True
                elif any(k in norm_hdr_clean for k in ("working capital", "effect on cash")):
                    cf_da_subhdr_active = False

        if stmt_type == "BS":
            if "authorized share capital" in norm_hdr or "authorised share capital" in norm_hdr or "authorized capital" in norm_hdr or "authorised capital" in norm_hdr:
                in_authorized_capital = True
            elif any(k in norm_hdr for k in ("issued ordinary", "issued, subscribed", "issued share capital", "paid-up", "paid up", "capital reserve", "revenue reserve", "unappropriated", "shareholders' equity")):
                in_authorized_capital = False

            # Update section header ONLY on pure header lines (no numbers) and never on "current portion of non-current..."
            if not vals_by_yr and "current portion" not in norm_hdr and "current maturity" not in norm_hdr:
                if "non-current assets" in norm_hdr or "non current assets" in norm_hdr:
                    bs_section = "NON_CURRENT_ASSETS"
                    in_authorized_capital = False
                elif "current assets" in norm_hdr and "non" not in norm_hdr:
                    bs_section = "CURRENT_ASSETS"
                elif (
                    norm_hdr_clean in ("equity", "equity and reserves", "capital and reserves", "equity and liabilities", "equity & liabilities", "represented by")
                    or "share capital and reserves" in norm_hdr
                    or "shareholders' equity" in norm_hdr
                    or "equity attributable" in norm_hdr
                ):
                    bs_section = "EQUITY"
                elif "non-current liabilities" in norm_hdr or "non current liabilities" in norm_hdr:
                    bs_section = "NON_CURRENT_LIABILITIES"
                    in_authorized_capital = False
                elif "current liabilities" in norm_hdr and "non" not in norm_hdr:
                    bs_section = "CURRENT_LIABILITIES"
                    in_authorized_capital = False
                elif norm_hdr_clean == "liabilities" or re.match(r"^liabilities\s+(?:rupees|rs\.?|pkr)\b", norm_hdr_clean):
                    bs_section = "LIABILITIES"
                    in_authorized_capital = False
                elif norm_hdr_clean == "assets" or re.match(r"^assets\s+(?:rupees|rs\.?|pkr)\b", norm_hdr_clean):
                    bs_section = "ASSETS" if is_bank else "NON_CURRENT_ASSETS"
                    in_authorized_capital = False
            elif any(k in norm_hdr for k in ("share capital and reserves", "equity attributable")) or ("share capital" in norm_hdr and "authorized" not in norm_hdr and "authorised" not in norm_hdr):
                if bs_section in (None, "CURRENT_ASSETS", "NON_CURRENT_LIABILITIES", "CURRENT_LIABILITIES", "LIABILITIES"):
                    bs_section = "EQUITY"
            if "held for sale" in norm_hdr and "liabilit" not in norm_hdr and bs_section == "CURRENT_ASSETS":
                bs_hfs_seen = True

        if not vals_by_yr:
            if stmt_type == "PL":
                if "non-refinery" in norm_hdr_clean or "non refinery" in norm_hdr_clean:
                    pl_in_post_tax_non_refinery = True
                if ("earnings per share" in norm_hdr_clean or "(loss) per share" in norm_hdr_clean or "loss per share" in norm_hdr_clean) and not any(
                    b in norm_hdr_clean for b in ("except for", "amounts in", "in thousand", "in million")
                ):
                    pl_in_eps_block = True
            is_section_banner = (
                norm_hdr_clean in (
                    "assets", "liabilities", "non-current assets", "non current assets",
                    "current assets", "equity", "equity and reserves", "represented by",
                    "equity and liabilities", "share capital and reserves",
                    "shareholders' equity", "non-current liabilities", "non current liabilities",
                    "current liabilities", "other income", "other expenses",
                    "operating activities", "investing activities", "financing activities",
                    "cash flows from operating activities", "cash flow from operating activities",
                    "cash flows from investing activities", "cash flow from investing activities",
                    "cash flows from financing activities", "cash flow from financing activities",
                    "adjustments for non-cash items", "adjustments for non cash items",
                    "adjustments for non-cash and other items", "effect of working capital changes",
                    "effect on cash flows due to working capital changes", "working capital changes",
                )
                or "cash flows from " in norm_hdr_clean
                or "cash flow from " in norm_hdr_clean
                or "adjustments for" in norm_hdr_clean
                or "non-refinery operations" in norm_hdr_clean
                or "non refinery operations" in norm_hdr_clean
                or "non-refinery income" in norm_hdr_clean
            )
            if label and len(label) <= 120 and not is_section_banner:
                prev_unnumbered_label = label
            else:
                prev_unnumbered_label = ""
            continue

        if stmt_type == "BS" and in_authorized_capital and not any(k in norm_hdr for k in ("issued ordinary", "issued, subscribed", "paid-up", "paid up")):
            # Do not mistake Authorised Share Capital or its label-less subtotal for Paid-Up Capital / Total Equity
            prev_unnumbered_label = ""
            continue

        # Propagate indented CF D&A sub-header context ("Depreciation / amortization on:" -> "- operating fixed assets")
        effective_label = label
        if stmt_type == "CF" and cf_da_subhdr_active and label:
            ll_child = label_lower.strip(" -–—•")
            if any(
                k in ll_child
                for k in (
                    "operating fixed assets", "property, plant and equipment", "property and equipment",
                    "right-of-use", "right of use", "intangible", "investment propert",
                    "development and production", "oil and gas",
                )
            ) and not any(b in ll_child for b in ("disposal", "gain", "loss", "written off", "impairment", "grant", "sale")):
                effective_label = f"Depreciation / amortization on {ll_child}"
            else:
                cf_da_subhdr_active = False

        concept = _map_label(effective_label, stmt_type, bs_section=bs_section, cf_section=cf_section) if effective_label else None
        if concept is None and label and prev_unnumbered_label:
            combined_label = f"{prev_unnumbered_label} {label}".strip()
            combined_concept = _map_label(combined_label, stmt_type, bs_section=bs_section, cf_section=cf_section)
            if combined_concept:
                concept = combined_concept
                label = combined_label
                label_lower = label.lower()
                norm_hdr = re.sub(r"\s*[-–—]\s*", "-", label_lower).strip()
        elif concept is not None and effective_label != label:
            label = effective_label
            label_lower = label.lower()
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
            if bs_section == "ASSETS" and "total_assets" not in seen_by_year[default_key]:
                concept = "total_assets"
                label = "Total Assets (Subtotal)"
            elif bs_section == "LIABILITIES" and "total_liabilities" not in seen_by_year[default_key]:
                concept = "total_liabilities"
                label = "Total Liabilities (Subtotal)"
            elif bs_section == "NON_CURRENT_ASSETS" and "non_current_assets" not in seen_by_year[default_key]:
                concept = "non_current_assets"
                label = "Total Non-Current Assets (Subtotal)"
            elif bs_section == "CURRENT_ASSETS":
                if "current_assets" not in seen_by_year[default_key]:
                    concept = "current_assets"
                    label = "Total Current Assets (Subtotal)"
                elif bs_hfs_seen:
                    # UK/Net-Assets BS format with 'Asset classified as held for sale' below Current Assets followed by CA+HFS subtotal (e.g. TREET FY2024 p.140)
                    ca_it_cur = next((i for i in items_by_year[default_key] if i.concept_code == "current_assets"), None)
                    cand_rv_h = vals_by_yr.get(default_key, (None,))[0]
                    if ca_it_cur and cand_rv_h is not None and cand_rv_h >= ca_it_cur.reported_value * 0.999 and cand_rv_h <= ca_it_cur.reported_value * 1.35:
                        for sk_h, (rv_h, rt_h, pv_h, rsn_h) in vals_by_yr.items():
                            if sk_h in items_by_year:
                                old_ca = next((i for i in items_by_year[sk_h] if i.concept_code == "current_assets"), None)
                                if old_ca is not None:
                                    old_ca.reported_value = rv_h
                                    old_ca.raw_value_text = rt_h
                                    old_ca.raw_label = "Total Current Assets incl. HFS (Subtotal)"
                                    old_ca.bbox = bbox
                        bs_hfs_seen = False
                        continue
                if "total_assets" not in seen_by_year[default_key] and not concept:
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

        # Capture label-less (or label-shifted sub-line) PL tax subtotal rows between PBT and PAT
        # (e.g. GAL FY2024 Current+Prior+Deferred -> Total Tax; TREET FY2024 Group+Associate -> Total Tax)
        if (
            stmt_type == "PL"
            and not concept
            and (
                not label
                or any(k in label_lower for k in ("associate", "group", "current", "deferred", "prior", "final", "minimum", "super"))
            )
            and "profit_before_tax" in seen_by_year[default_key]
            and "profit_after_tax" not in seen_by_year[default_key]
        ):
            for sk, (rv, rt, pv, rsn) in vals_by_yr.items():
                if sk in pl_tax_subtotals:
                    pl_tax_subtotals[sk].append((pg_num, rv, rt, pv, rsn, bbox))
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

        # Handle multi-row EPS total blocks (e.g. ATRL Refinery+Non-refinery EPS, SEARL Continuing+Discontinued EPS)
        if stmt_type == "PL" and pl_in_eps_block and "eps_basic" not in seen_by_year[default_key]:
            if label and any(k in label_lower for k in ("refinery", "non-refinery", "continuing", "discontinued")):
                for sk, (rv, rt, pv, rsn) in vals_by_yr.items():
                    if sk in pl_eps_block_rows and abs(rv) <= 5000:
                        pl_eps_block_rows[sk].append((pg_num, rv, rt, pv, rsn, bbox))
                continue
            elif not label and pl_eps_block_rows[default_key]:
                cand_v = vals_by_yr.get(default_key, (None,))[0]
                comp_sum = sum(x[1] for x in pl_eps_block_rows[default_key])
                if cand_v is not None and abs(cand_v) <= 5000 and abs(comp_sum - cand_v) <= 0.10:
                    concept = "eps_basic"
                    label = "Earnings per share - basic and diluted (Total)"
                    label_lower = label.lower()
                pl_in_eps_block = False

        # Handle post-tax non-refinery subtotal block on ATRL Consolidated PL (below refinery PAT, above total PAT)
        if stmt_type == "PL" and pl_in_post_tax_non_refinery:
            if not concept and not label and pl_post_tax_non_refinery_rows[default_key]:
                cand_v = vals_by_yr.get(default_key, (None,))[0]
                comp_sum = sum(x[1] for x in pl_post_tax_non_refinery_rows[default_key])
                if cand_v is not None and abs(comp_sum - cand_v) <= max(5.0, abs(cand_v) * 0.01):
                    concept = "post_tax_non_refinery_income"
                    label = "Non-refinery operations - net (Subtotal)"
                    label_lower = label.lower()
                    pl_in_post_tax_non_refinery = False
            elif concept == "profit_after_tax":
                # If only a single post-tax associate line appeared before total PAT (e.g. ATRL H1 p.36), promote it
                if "post_tax_non_refinery_income" not in seen_by_year[default_key] and pl_post_tax_non_refinery_rows[default_key]:
                    for sk in slot_keys:
                        rows_nr = pl_post_tax_non_refinery_rows[sk]
                        if rows_nr and "post_tax_non_refinery_income" not in seen_by_year[sk]:
                            tot_nr = sum(x[1] for x in rows_nr)
                            r0 = rows_nr[0]
                            seen_by_year[sk].add("post_tax_non_refinery_income")
                            items_by_year[sk].append(
                                ExtractedLineItem(
                                    concept_code="post_tax_non_refinery_income",
                                    raw_label=r0[6] if len(rows_nr) == 1 else "Non-refinery operations - net",
                                    reported_value=tot_nr,
                                    page_number=r0[0],
                                    statement_type="PL",
                                    fiscal_year=slot_meta[sk]["yr"],
                                    is_comparative=slot_meta[sk]["is_comp"],
                                    bbox=r0[5],
                                    raw_value_text=r0[2] if len(rows_nr) == 1 else f"derived(sum:{len(rows_nr)} lines)",
                                    value_origin="REPORTED" if len(rows_nr) == 1 else "DERIVED",
                                )
                            )
                pl_in_post_tax_non_refinery = False
            elif label and concept != "post_tax_non_refinery_income":
                for sk, (rv, rt, pv, rsn) in vals_by_yr.items():
                    if sk in pl_post_tax_non_refinery_rows:
                        pl_post_tax_non_refinery_rows[sk].append((pg_num, rv, rt, pv, rsn, bbox, label))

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

        # Handle label-less CF Net Change in Cash subtotal immediately after net_cash_cff (e.g. SSGC FY2026 Consolidated CF p.13)
        if stmt_type == "CF" and not concept and not label and cf_section == "RECONCILIATION" and "net_change_in_cash" not in seen_by_year[default_key]:
            cfo_it = next((i for i in items_by_year[default_key] if i.concept_code == "net_cash_cfo"), None)
            cfi_it = next((i for i in items_by_year[default_key] if i.concept_code == "net_cash_cfi"), None)
            cff_it = next((i for i in items_by_year[default_key] if i.concept_code == "net_cash_cff"), None)
            cand_rv = vals_by_yr.get(default_key, (None,))[0]
            if cfo_it and cfi_it and cff_it and cand_rv is not None:
                calc_chg = cfo_it.reported_value + cfi_it.reported_value + cff_it.reported_value
                if abs(calc_chg - cand_rv) <= max(5.0, abs(calc_chg) * 0.01):
                    concept = "net_change_in_cash"
                    label = "Net increase / (decrease) in cash and cash equivalents (Subtotal)"

        if not concept or concept.endswith("_header"):
            continue

        # NRL/PAEL/SNGP Net Revenue guard: if an earlier row captured turnover_net without "net" in its label,
        # and a subsequent row explicitly says "Net revenue"/"Net sales"/"Net turnover" or "Revenue and tariff adjustment",
        # promote the earlier row to turnover_gross so turnover_net - cost_of_sales == gross_profit.
        if stmt_type == "PL" and concept == "turnover_net" and (
            re.search(r"\bnet\b", label_lower) or "tariff adjustment" in label_lower
        ):
            for sk in slot_keys:
                if "turnover_net" in seen_by_year[sk] and "turnover_gross" not in seen_by_year[sk]:
                    prev_net = next((it for it in items_by_year[sk] if it.concept_code == "turnover_net"), None)
                    if prev_net is not None and not re.search(r"\bnet\b", prev_net.raw_label.lower()) and "tariff adjustment" not in prev_net.raw_label.lower():
                        prev_net.concept_code = "turnover_gross"
                        seen_by_year[sk].add("turnover_gross")
                        seen_by_year[sk].discard("turnover_net")

        # ICAP Levy / Final Tax multi-line accumulation & PBT-before-levy upgrade (e.g. TREET FY2024 p.141:
        # "Profit before taxation" -> "Minimum tax differential" + "Final tax" -> "(Loss)/profit before income tax")
        if stmt_type == "PL" and concept == "levy_final_tax":
            for sk, (raw_val, raw_txt, prop_val, reason) in vals_by_yr.items():
                if sk in pl_levy_candidates:
                    pl_levy_candidates[sk].append(
                        ExtractedLineItem(
                            concept_code="levy_final_tax",
                            raw_label=label,
                            reported_value=raw_val,
                            page_number=pg_num,
                            statement_type="PL",
                            fiscal_year=slot_meta[sk]["yr"],
                            note_ref=note_ref,
                            is_comparative=slot_meta[sk]["is_comp"],
                            bbox=bbox,
                            raw_value_text=raw_txt,
                            proposed_value=prop_val,
                            correction_reason=reason,
                            value_origin="REPORTED",
                        )
                    )
            last_mapped_code = concept
            continue

        if stmt_type == "PL" and concept == "profit_before_tax" and "before income tax" in label_lower:
            for sk in slot_keys:
                if "profit_before_tax" in seen_by_year[sk] and "profit_before_levy_and_tax" not in seen_by_year[sk]:
                    prev_pbt = next((it for it in items_by_year[sk] if it.concept_code == "profit_before_tax"), None)
                    if prev_pbt is not None and "before income tax" not in prev_pbt.raw_label.lower():
                        prev_pbt.concept_code = "profit_before_levy_and_tax"
                        seen_by_year[sk].add("profit_before_levy_and_tax")
                        seen_by_year[sk].discard("profit_before_tax")

        # IFRS 5 / Refinery bottom-line PAT upgrade: if an earlier row captured PAT "from continuing operations"
        # or "from refinery operations", and a subsequent row reports total "Profit/Loss for the year/period",
        # replace profit_after_tax with the total bottom-line figure (preserving the earlier line as continuing PAT).
        if stmt_type == "PL" and concept == "profit_after_tax" and not any(
            k in label_lower for k in ("continuing", "refinery", "discontinued", "non-refinery")
        ):
            for sk in slot_keys:
                if "profit_after_tax" in seen_by_year[sk]:
                    prev_pat = next((it for it in items_by_year[sk] if it.concept_code == "profit_after_tax"), None)
                    if prev_pat is not None and any(
                        k in prev_pat.raw_label.lower() for k in ("continuing", "refinery")
                    ):
                        prev_pat.concept_code = "profit_after_tax_continuing"
                        seen_by_year[sk].add("profit_after_tax_continuing")
                        seen_by_year[sk].discard("profit_after_tax")

        if stmt_type == "CF":
            if any(h in norm_hdr for h in ("investing activities", "financing activities")):
                cf_past_cfo_adjustments = True
            if concept in ("cash_generated_from_operations", "net_cash_cfo", "net_cash_cfi", "capex", "net_cash_cff"):
                cf_past_cfo_adjustments = True
            if concept == "net_cash_cfo":
                cf_section = "INVESTING"
            elif concept == "net_cash_cfi":
                cf_section = "FINANCING"
            elif concept == "net_cash_cff":
                cf_section = "RECONCILIATION"

            if concept == "capex":
                is_comb_capex = "capital expenditure" in label_lower
                is_bare_asset_lbl = label_lower.strip(" .:-") in (
                    "property, plant and equipment",
                    "operating fixed assets",
                    "capital work in progress",
                    "capital work-in-progress",
                    "development and production assets",
                    "exploration and evaluation assets",
                    "oil and gas properties",
                )
                for sk, (raw_val, raw_txt, prop_val, reason) in vals_by_yr.items():
                    if sk not in cf_capex_candidates:
                        continue
                    # Bare labels ("Property, plant and equipment", "Capital work in progress") require cash outflow (< 0)
                    if is_bare_asset_lbl and raw_val >= 0:
                        continue
                    # CapEx lines on CF are cash outflows (< 0); skip accidental positive inflows unless labeled capital expenditure
                    if raw_val > 0 and not is_comb_capex:
                        continue
                    if raw_val == 0:
                        continue
                    yr_num = slot_meta[sk]["yr"]
                    cf_capex_candidates[sk].append(
                        (
                            is_comb_capex,
                            ExtractedLineItem(
                                concept_code="capex",
                                raw_label=label,
                                reported_value=-abs(raw_val),
                                page_number=pg_num,
                                statement_type="CF",
                                fiscal_year=yr_num,
                                note_ref=note_ref,
                                is_comparative=slot_meta[sk]["is_comp"],
                                bbox=bbox,
                                raw_value_text=raw_txt,
                                proposed_value=-abs(prop_val) if prop_val is not None else None,
                                correction_reason=reason,
                                value_origin="REPORTED",
                            ),
                        )
                    )
                last_mapped_code = concept
                continue

            if concept == "cash_transfer_merger":
                for sk, (raw_val, raw_txt, prop_val, reason) in vals_by_yr.items():
                    if sk not in cf_xfer_candidates:
                        continue
                    yr_num = slot_meta[sk]["yr"]
                    cf_xfer_candidates[sk].append(
                        ExtractedLineItem(
                            concept_code="cash_transfer_merger",
                            raw_label=label,
                            reported_value=raw_val,
                            page_number=pg_num,
                            statement_type="CF",
                            fiscal_year=yr_num,
                            note_ref=note_ref,
                            is_comparative=slot_meta[sk]["is_comp"],
                            bbox=bbox,
                            raw_value_text=raw_txt,
                            proposed_value=prop_val,
                            correction_reason=reason,
                            value_origin="REPORTED",
                        )
                    )
                last_mapped_code = concept
                continue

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
                                value_origin="REPORTED",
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

    # Resolve multi-line CF depreciation & amortisation, CapEx, and merger cash transfers with full component provenance
    if stmt_type == "CF":
        for sk in slot_keys:
            # 1) D&A resolution
            cands = cf_da_candidates.get(sk) or []
            if cands and "depreciation_amortisation" not in seen_by_year[sk]:
                comb_items = [it for is_c, it in cands if is_c]
                comp_items = [it for is_c, it in cands if not is_c]
                comp_sum = sum(abs(it.reported_value) for it in comp_items)
                if comb_items and (not comp_items or max(abs(it.reported_value) for it in comb_items) >= 0.85 * comp_sum):
                    chosen_da = max(comb_items, key=lambda it: abs(it.reported_value))
                    chosen_da.value_origin = "REPORTED"
                    items_by_year[sk].append(chosen_da)
                    seen_by_year[sk].add("depreciation_amortisation")
                else:
                    dedup_da: List[ExtractedLineItem] = []
                    seen_pairs: set[Tuple[str, float]] = set()
                    for _, it in cands:
                        pk = (it.raw_label.strip().lower(), round(abs(it.reported_value), 2))
                        if pk not in seen_pairs:
                            seen_pairs.add(pk)
                            dedup_da.append(it)
                    if dedup_da:
                        first_da = dedup_da[0]
                        if len(dedup_da) == 1:
                            first_da.value_origin = "REPORTED"
                            items_by_year[sk].append(first_da)
                        else:
                            total_da = sum(abs(it.reported_value) for it in dedup_da)
                            joined_lbl = (" + ".join(it.raw_label for it in dedup_da))[:245]
                            any_prop = [it.proposed_value for it in dedup_da if it.proposed_value is not None]
                            sum_prop = (
                                sum(abs(it.proposed_value) if it.proposed_value is not None else abs(it.reported_value) for it in dedup_da)
                                if any_prop
                                else None
                            )
                            comp_ev = _build_derived_evidence(
                                formula="sum(cf_da_components)",
                                components=[
                                    {
                                        "label": it.raw_label,
                                        "raw_value_text": it.raw_value_text,
                                        "reported_value": abs(it.reported_value),
                                        "page_number": it.page_number,
                                        "bbox": it.bbox,
                                    }
                                    for it in dedup_da
                                ],
                                source_section="CF_STATEMENT",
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
                                    raw_value_text=f"derived(sum:{len(dedup_da)} lines)",
                                    proposed_value=sum_prop,
                                    correction_reason=None,
                                    verification_evidence=comp_ev,
                                    value_origin="DERIVED",
                                )
                            )
                        seen_by_year[sk].add("depreciation_amortisation")

            # 2) CapEx resolution (single verbatim line -> REPORTED; multi-line PPE+CWIP+Intangibles -> DERIVED with full component provenance)
            cap_cands = cf_capex_candidates.get(sk) or []
            if cap_cands and "capex" not in seen_by_year[sk]:
                comb_cap = [it for is_c, it in cap_cands if is_c]
                comp_cap = [it for is_c, it in cap_cands if not is_c]
                comp_cap_sum = sum(abs(it.reported_value) for it in comp_cap)
                if comb_cap and (not comp_cap or max(abs(it.reported_value) for it in comb_cap) >= 0.85 * comp_cap_sum):
                    chosen_cap = max(comb_cap, key=lambda it: abs(it.reported_value))
                    chosen_cap.value_origin = "REPORTED"
                    items_by_year[sk].append(chosen_cap)
                    seen_by_year[sk].add("capex")
                else:
                    dedup_cap: List[ExtractedLineItem] = []
                    seen_cp: set[Tuple[str, float]] = set()
                    for _, it in cap_cands:
                        pk = (it.raw_label.strip().lower(), round(abs(it.reported_value), 2))
                        if pk not in seen_cp:
                            seen_cp.add(pk)
                            dedup_cap.append(it)
                    if dedup_cap:
                        first_cap = dedup_cap[0]
                        if len(dedup_cap) == 1:
                            first_cap.value_origin = "REPORTED"
                            items_by_year[sk].append(first_cap)
                        else:
                            total_cap = -sum(abs(it.reported_value) for it in dedup_cap)
                            joined_lbl = (" + ".join(it.raw_label for it in dedup_cap))[:245]
                            cap_ev = _build_derived_evidence(
                                formula="sum(cf_capex_components)",
                                components=[
                                    {
                                        "label": it.raw_label,
                                        "raw_value_text": it.raw_value_text,
                                        "reported_value": it.reported_value,
                                        "page_number": it.page_number,
                                        "bbox": it.bbox,
                                    }
                                    for it in dedup_cap
                                ],
                                source_section="CF_INVESTING",
                            )
                            items_by_year[sk].append(
                                ExtractedLineItem(
                                    concept_code="capex",
                                    raw_label=joined_lbl,
                                    reported_value=total_cap,
                                    page_number=first_cap.page_number,
                                    statement_type="CF",
                                    fiscal_year=first_cap.fiscal_year,
                                    note_ref=first_cap.note_ref,
                                    is_comparative=first_cap.is_comparative,
                                    bbox=first_cap.bbox,
                                    raw_value_text=f"derived(sum:{len(dedup_cap)} lines)",
                                    verification_evidence=cap_ev,
                                    value_origin="DERIVED",
                                )
                            )
                        seen_by_year[sk].add("capex")

            # 3) Merger/demerger cash transfer reconciliation lines (summed cleanly into single concept)
            xfer_cands = cf_xfer_candidates.get(sk) or []
            if xfer_cands and "cash_transfer_merger" not in seen_by_year[sk]:
                if len(xfer_cands) == 1:
                    xfer_cands[0].value_origin = "REPORTED"
                    items_by_year[sk].append(xfer_cands[0])
                else:
                    tot_x = sum(it.reported_value for it in xfer_cands)
                    fx0 = xfer_cands[0]
                    x_ev = _build_derived_evidence(
                        formula="sum(cf_cash_transfer_components)",
                        components=[
                            {
                                "label": it.raw_label,
                                "raw_value_text": it.raw_value_text,
                                "reported_value": it.reported_value,
                                "page_number": it.page_number,
                                "bbox": it.bbox,
                            }
                            for it in xfer_cands
                        ],
                        source_section="CF_RECONCILIATION",
                    )
                    items_by_year[sk].append(
                        ExtractedLineItem(
                            concept_code="cash_transfer_merger",
                            raw_label=(" + ".join(it.raw_label for it in xfer_cands))[:245],
                            reported_value=tot_x,
                            page_number=fx0.page_number,
                            statement_type="CF",
                            fiscal_year=fx0.fiscal_year,
                            is_comparative=fx0.is_comparative,
                            bbox=fx0.bbox,
                            raw_value_text=f"derived(sum:{len(xfer_cands)} lines)",
                            verification_evidence=x_ev,
                            value_origin="DERIVED",
                        )
                    )
                seen_by_year[sk].add("cash_transfer_merger")

    # Resolve multi-line PL ICAP levies (Minimum tax differential + Final tax) with full component provenance
    if stmt_type == "PL":
        for sk in slot_keys:
            l_cands = pl_levy_candidates.get(sk) or []
            if l_cands and "levy_final_tax" not in seen_by_year[sk]:
                dedup_l: List[ExtractedLineItem] = []
                seen_lp: set[Tuple[str, float]] = set()
                for it in l_cands:
                    pk = (it.raw_label.strip().lower(), round(it.reported_value, 2))
                    if pk not in seen_lp:
                        seen_lp.add(pk)
                        dedup_l.append(it)
                if len(dedup_l) == 1:
                    items_by_year[sk].append(dedup_l[0])
                elif len(dedup_l) > 1:
                    tot_l = sum(it.reported_value for it in dedup_l)
                    fl0 = dedup_l[0]
                    l_ev = _build_derived_evidence(
                        formula="sum(pl_levy_components)",
                        components=[
                            {"label": it.raw_label, "raw_value_text": it.raw_value_text, "reported_value": it.reported_value, "page_number": it.page_number, "bbox": it.bbox}
                            for it in dedup_l
                        ],
                        source_section="PL_LEVIES",
                    )
                    items_by_year[sk].append(
                        ExtractedLineItem(
                            concept_code="levy_final_tax",
                            raw_label=(" + ".join(it.raw_label for it in dedup_l))[:245],
                            reported_value=tot_l,
                            page_number=fl0.page_number,
                            statement_type="PL",
                            fiscal_year=fl0.fiscal_year,
                            is_comparative=fl0.is_comparative,
                            bbox=fl0.bbox,
                            raw_value_text=f"derived(sum:{len(dedup_l)} lines)",
                            verification_evidence=l_ev,
                            value_origin="DERIVED",
                        )
                    )
                seen_by_year[sk].add("levy_final_tax")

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

        # PL verbatim unlabeled Income Tax subtotal rescue (when Income Tax is split across Current/Prior/Deferred
        # or Group/Associate lines followed by a printed unlabeled total row right before Profit for the year, e.g. GAL FY24, TREET FY23)
        if stmt_type == "PL" and pl_tax_subtotals.get(sk):
            pbt_it_t = vals.get("profit_before_tax")
            tax_it_t = vals.get("income_tax")
            pat_it_t = vals.get("profit_after_tax")
            if pbt_it_t and pat_it_t:
                pbt_v_t = pbt_it_t.reported_value
                pat_v_t = pat_it_t.reported_value
                tol_t = max(5.0, abs(pbt_v_t) * 0.015)
                cur_ok = bool(
                    tax_it_t is not None
                    and (
                        abs((pbt_v_t + tax_it_t.reported_value) - pat_v_t) <= tol_t
                        or abs((pbt_v_t - abs(tax_it_t.reported_value)) - pat_v_t) <= tol_t
                    )
                )
                if not cur_ok:
                    for pg_n, rv, rt, pv, rsn, bx in pl_tax_subtotals[sk]:
                        cand_v = pv if pv is not None else rv
                        if abs((pbt_v_t + cand_v) - pat_v_t) <= tol_t or abs((pbt_v_t - abs(cand_v)) - pat_v_t) <= tol_t:
                            if tax_it_t is not None and tax_it_t in items:
                                items.remove(tax_it_t)
                            new_tax = ExtractedLineItem(
                                concept_code="income_tax",
                                raw_label="Income Tax (Unlabeled Subtotal)",
                                reported_value=rv,
                                page_number=pg_n,
                                statement_type="PL",
                                fiscal_year=yr,
                                is_comparative=is_comp,
                                bbox=bx,
                                raw_value_text=rt,
                                proposed_value=pv,
                                correction_reason=rsn,
                                value_origin="REPORTED",
                            )
                            items.append(new_tax)
                            vals["income_tax"] = new_tax
                            break

        # Derive total_assets / total_liabilities / total_equity from subtotals when unlabelled
        if stmt_type == "BS":
            ncl_it = vals.get("non_current_liabilities")
            cl_it = vals.get("current_liabilities")
            nca_it = vals.get("non_current_assets")
            ca_it = vals.get("current_assets")
            ta_it = vals.get("total_assets")
            ta_target = (ta_it.proposed_value if (ta_it and ta_it.proposed_value) else (ta_it.reported_value if ta_it else None))

            if "total_liabilities" not in vals and liab_subtotals.get(sk):
                for pg_n, rv, rt, pv, rsn, bx in liab_subtotals[sk]:
                    cand_v = pv if pv is not None else rv
                    if ncl_it and cl_it and abs(cand_v - (ncl_it.reported_value + cl_it.reported_value)) <= max(5.0, abs(cand_v) * 0.01):
                        li = ExtractedLineItem("total_liabilities", "Total Liabilities (Subtotal)", rv, pg_n, "BS", yr, is_comparative=is_comp, bbox=bx, raw_value_text=rt, proposed_value=pv, correction_reason=rsn, value_origin="REPORTED")
                        items.append(li)
                        vals["total_liabilities"] = li
                        break
                    elif ta_target and abs(cand_v - ta_target) <= max(5.0, abs(ta_target) * 0.01):
                        if "total_equity_and_liabilities" not in vals:
                            li = ExtractedLineItem("total_equity_and_liabilities", "Total Equity and Liabilities (Subtotal)", rv, pg_n, "BS", yr, is_comparative=is_comp, bbox=bx, raw_value_text=rt, proposed_value=pv, correction_reason=rsn, value_origin="REPORTED")
                            items.append(li)
                            vals["total_equity_and_liabilities"] = li

            if "total_liabilities" not in vals and ncl_it and cl_it:
                tl_ev = _build_derived_evidence(
                    formula="non_current_liabilities + current_liabilities",
                    components=[
                        {"concept": "non_current_liabilities", "label": ncl_it.raw_label, "raw_value_text": ncl_it.raw_value_text, "reported_value": ncl_it.reported_value, "page_number": ncl_it.page_number, "bbox": ncl_it.bbox},
                        {"concept": "current_liabilities", "label": cl_it.raw_label, "raw_value_text": cl_it.raw_value_text, "reported_value": cl_it.reported_value, "page_number": cl_it.page_number, "bbox": cl_it.bbox},
                    ],
                    source_section="BS_LIABILITIES",
                )
                li = ExtractedLineItem(
                    "total_liabilities",
                    "Derived Total Liabilities (NCL + CL)",
                    ncl_it.reported_value + cl_it.reported_value,
                    cl_it.page_number,
                    "BS",
                    yr,
                    is_comparative=is_comp,
                    bbox=cl_it.bbox,
                    raw_value_text="derived(NCL+CL)",
                    verification_evidence=tl_ev,
                    value_origin="DERIVED",
                )
                items.append(li)
                vals["total_liabilities"] = li

            # Resolve unlabeled Total Equity BEFORE audited E&L - Equity fallback (e.g. AIRLINK FY2023, TREET FY2023)
            if "total_equity" not in vals and equity_subtotals.get(sk):
                chosen = None
                tl_it = vals.get("total_liabilities")
                eq_own = vals.get("equity_attributable_owners")
                nci_it = vals.get("non_controlling_interest")
                if ta_target and tl_it:
                    expected_eq = ta_target - tl_it.reported_value
                    for cand in equity_subtotals[sk]:
                        cv = cand[3] if cand[3] is not None else cand[1]
                        if abs(cv - expected_eq) <= max(5.0, abs(ta_target) * 0.001):
                            chosen = cand
                            break
                if chosen is None and eq_own and nci_it:
                    expected_eq2 = eq_own.reported_value + nci_it.reported_value
                    for cand in equity_subtotals[sk]:
                        cv = cand[3] if cand[3] is not None else cand[1]
                        if abs(cv - expected_eq2) <= max(5.0, abs(expected_eq2) * 0.005):
                            chosen = cand
                            break
                if chosen is None and nca_it and ca_it and tl_it:
                    expected_eq3 = (nca_it.reported_value + ca_it.reported_value) - tl_it.reported_value
                    for cand in equity_subtotals[sk]:
                        cv = cand[3] if cand[3] is not None else cand[1]
                        if abs(cv - expected_eq3) <= max(5.0, abs(nca_it.reported_value + ca_it.reported_value) * 0.001):
                            chosen = cand
                            break
                if chosen is None and ta_target and tl_it and vals.get("revaluation_reserve"):
                    # Handle statements printing an unlabeled capital+reserves+NCI subtotal followed by
                    # 'Share of revaluation reserve of associates - net' / 'Surplus on revaluation' before Liabilities (e.g. FFC FY2023 p.350)
                    rev_it = vals["revaluation_reserve"]
                    expected_eq_r = ta_target - tl_it.reported_value
                    for cand in equity_subtotals[sk]:
                        cv = cand[3] if cand[3] is not None else cand[1]
                        if abs((cv + rev_it.reported_value) - expected_eq_r) <= max(5.0, abs(ta_target) * 0.001):
                            pg_c, rv_c, rt_c, pv_c, rsn_c, bx_c = cand
                            eq_ev = _build_derived_evidence(
                                formula="equity_subtotal + revaluation_reserve",
                                components=[
                                    {"concept": "equity_subtotal", "label": "Equity Subtotal (before revaluation reserve)", "raw_value_text": rt_c, "reported_value": cv, "page_number": pg_c, "bbox": bx_c},
                                    {"concept": "revaluation_reserve", "label": rev_it.raw_label, "raw_value_text": rev_it.raw_value_text, "reported_value": rev_it.reported_value, "page_number": rev_it.page_number, "bbox": rev_it.bbox},
                                ],
                                source_section="BS_EQUITY",
                            )
                            li = ExtractedLineItem(
                                "total_equity",
                                "Derived Total Equity (Subtotal + Revaluation Reserve)",
                                cv + rev_it.reported_value,
                                rev_it.page_number,
                                "BS",
                                yr,
                                is_comparative=is_comp,
                                bbox=rev_it.bbox,
                                raw_value_text=f"derived({rt_c}+{rev_it.raw_value_text})",
                                verification_evidence=eq_ev,
                                value_origin="DERIVED",
                            )
                            items.append(li)
                            vals["total_equity"] = li
                            chosen = None
                            break
                if "total_equity" not in vals:
                    if chosen is None:
                        chosen = max(equity_subtotals[sk], key=lambda c: (c[3] if c[3] is not None else c[1], equity_subtotals[sk].index(c)))
                    pg_n, rv, rt, pv, rsn, bx = chosen
                    li = ExtractedLineItem("total_equity", "Total Equity (Subtotal)", rv, pg_n, "BS", yr, is_comparative=is_comp, bbox=bx, raw_value_text=rt, proposed_value=pv, correction_reason=rsn, value_origin="REPORTED")
                    items.append(li)
                    vals["total_equity"] = li

            # Derive Total Equity = Equity attributable to owners + Non-controlling interest when explicit subtotal wasn't captured
            if "total_equity" not in vals and vals.get("equity_attributable_owners") and vals.get("non_controlling_interest"):
                eq_own_i = vals["equity_attributable_owners"]
                nci_i = vals["non_controlling_interest"]
                te_ev = _build_derived_evidence(
                    formula="equity_attributable_owners + non_controlling_interest",
                    components=[
                        {"concept": "equity_attributable_owners", "label": eq_own_i.raw_label, "raw_value_text": eq_own_i.raw_value_text, "reported_value": eq_own_i.reported_value, "page_number": eq_own_i.page_number, "bbox": eq_own_i.bbox},
                        {"concept": "non_controlling_interest", "label": nci_i.raw_label, "raw_value_text": nci_i.raw_value_text, "reported_value": nci_i.reported_value, "page_number": nci_i.page_number, "bbox": nci_i.bbox},
                    ],
                    source_section="BS_EQUITY",
                )
                li_te = ExtractedLineItem(
                    "total_equity",
                    "Derived Total Equity (Owners + NCI)",
                    eq_own_i.reported_value + nci_i.reported_value,
                    nci_i.page_number,
                    "BS",
                    yr,
                    is_comparative=is_comp,
                    bbox=nci_i.bbox,
                    raw_value_text="derived(Owners+NCI)",
                    verification_evidence=te_ev,
                    value_origin="DERIVED",
                )
                items.append(li_te)
                vals["total_equity"] = li_te

            # Net-Assets BS format (e.g. Assets -> Liabilities -> Represented by: Equity with no explicit Total Assets row):
            # Derive Total Assets = NCA + CA ONLY when strictly proved by (NCA + CA) == (Total Equity + Total Liabilities) <= 0.1%
            if "total_assets" not in vals and nca_it and ca_it:
                te_cur = vals.get("total_equity")
                tl_cur = vals.get("total_liabilities")
                sum_a = nca_it.reported_value + ca_it.reported_value
                if te_cur and tl_cur and sum_a > 0:
                    if abs(sum_a - (te_cur.reported_value + tl_cur.reported_value)) <= max(5.0, abs(sum_a) * 0.001):
                        ta_ev = _build_derived_evidence(
                            formula="non_current_assets + current_assets",
                            components=[
                                {"concept": "non_current_assets", "label": nca_it.raw_label, "raw_value_text": nca_it.raw_value_text, "reported_value": nca_it.reported_value, "page_number": nca_it.page_number, "bbox": nca_it.bbox},
                                {"concept": "current_assets", "label": ca_it.raw_label, "raw_value_text": ca_it.raw_value_text, "reported_value": ca_it.reported_value, "page_number": ca_it.page_number, "bbox": ca_it.bbox},
                            ],
                            source_section="BS_ASSETS",
                        )
                        li_ta = ExtractedLineItem(
                            "total_assets",
                            "Derived Total Assets (NCA + CA)",
                            sum_a,
                            ca_it.page_number,
                            "BS",
                            yr,
                            is_comparative=is_comp,
                            bbox=ca_it.bbox,
                            raw_value_text="derived(NCA+CA)",
                            verification_evidence=ta_ev,
                            value_origin="DERIVED",
                        )
                        items.append(li_ta)
                        vals["total_assets"] = li_ta
                        ta_it = li_ta
                        ta_target = sum_a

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
                            el_ev = _build_derived_evidence(
                                formula="total_equity_and_liabilities - total_equity",
                                components=[
                                    {"concept": "total_equity_and_liabilities", "label": tel_it.raw_label, "raw_value_text": tel_it.raw_value_text, "reported_value": tel_it.reported_value, "page_number": tel_it.page_number, "bbox": tel_it.bbox},
                                    {"concept": "total_equity", "label": te_it.raw_label, "raw_value_text": te_it.raw_value_text, "reported_value": te_it.reported_value, "page_number": te_it.page_number, "bbox": te_it.bbox},
                                ],
                                source_section="BS_EQUITY_AND_LIABILITIES",
                            )
                            li = ExtractedLineItem(
                                "total_liabilities",
                                "Derived Total Liabilities (Audited E&L - Equity)",
                                implied_tl,
                                tel_it.page_number,
                                "BS",
                                yr,
                                is_comparative=is_comp,
                                bbox=tel_it.bbox,
                                raw_value_text="derived(E&L-Equity)",
                                verification_evidence=el_ev,
                                value_origin="DERIVED",
                            )
                            items.append(li)
                            vals["total_liabilities"] = li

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
                    it.value_origin = "REPAIRED"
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
                err_exp = abs((pbt_v - tax_v) - pat_v)
                err_cred = abs((pbt_v + tax_v) - pat_v)
                tol_exp = max(100.0, 0.05 * abs(pbt_v))
                if pat_v < pbt_v and err_exp <= tol_exp and err_exp * 4.0 < err_cred:
                    tax_it.reported_value = -abs(tax_v)
                    ev_tax = f"Canonicalized unsigned tax expense to negative (PBT - Tax = PAT): raw={tax_it.raw_value_text}"
                    tax_it.verification_evidence = ev_tax
                    tax_it.value_origin = "REPAIRED"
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
        if rev is not None and pat is not None and abs(rev) > 0 and (abs(pat) / abs(rev)) > 50.0:
            errors.append(f"PL internal magnitude corruption (OCR dot/comma garble): |PAT|={abs(pat):,.0f} vs |Rev|={abs(rev):,.0f}")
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
        disc = vals.get("profit_discontinued_operations")
        post_nr = vals.get("post_tax_non_refinery_income")
        pat_cont = vals.get("profit_after_tax_continuing")
        if pbt is not None and tax is not None and pat is not None and abs(pbt) > 0:
            tol_p = max(5.0, abs(pbt) * 0.05)

            def _pbt_tax_equals(target_pat: float) -> bool:
                return (
                    abs((pbt - abs(tax)) - target_pat) <= tol_p
                    or abs((pbt + tax) - target_pat) <= tol_p
                    or (levy is not None and (
                        abs((pbt - abs(tax) - abs(levy)) - target_pat) <= tol_p
                        or abs((pbt + tax + levy) - target_pat) <= tol_p
                    ))
                )

            tax_ok = _pbt_tax_equals(pat)
            # IFRS 5 Discontinued Operations reconciliation: PBT + Tax [+ Levy] + DiscontinuedOps == PAT
            if not tax_ok and disc is not None:
                tol_d = max(tol_p, abs(pat) * 0.02, abs(disc) * 0.02)
                if pat_cont is not None:
                    tax_ok = _pbt_tax_equals(pat_cont) and abs((pat_cont + disc) - pat) <= tol_d
                else:
                    tax_ok = _pbt_tax_equals(pat - disc)
            # Post-tax Non-Refinery / Associate reconciliation (e.g. ATRL): PBT_ref + Tax_ref + NonRefinery == PAT
            if not tax_ok and post_nr is not None:
                tol_nr = max(tol_p, abs(pat) * 0.02, abs(post_nr) * 0.02)
                if pat_cont is not None:
                    tax_ok = _pbt_tax_equals(pat_cont) and abs((pat_cont + post_nr) - pat) <= tol_nr
                else:
                    tax_ok = _pbt_tax_equals(pat - post_nr)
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
            fx_eff = vals.get("fx_effect_on_cash") or 0.0
            xfer = vals.get("cash_transfer_merger") or 0.0
            # IAS 7 cash roll-forward: Begin + NetChange + FXEffect + MergerTransfer == Ending
            direct_ok = abs((beg + chg) - end) <= max(5.0, abs(end) * 0.03)
            reconciled_end = beg + chg + fx_eff + xfer
            ias7_ok = (fx_eff != 0.0 or xfer != 0.0) and abs(reconciled_end - end) <= max(5.0, abs(end) * 0.015)
            if not direct_ok and not ias7_ok:
                errors.append(
                    f"CF cash roll-forward mismatch: Begin+NetChange+FX+Xfer={reconciled_end:,.0f} vs Ending={end:,.0f}"
                )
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
    rgb = img.convert("RGB")
    gray = ImageOps.grayscale(rgb)
    # Vectorized detection & inversion of white-on-dark-colored table cells (e.g. AIRLINK FY2024 white digits on dark blue fill)
    # without altering normal grayscale / black-on-white scans.
    try:
        import numpy as np  # type: ignore

        w, h = rgb.size
        small_arr = np.asarray(rgb.resize((max(1, w // 8), max(1, h // 8))), dtype=np.int16)
        s_sat = small_arr.max(axis=2) - small_arr.min(axis=2)
        s_lum = 0.299 * small_arr[:, :, 0] + 0.587 * small_arr[:, :, 1] + 0.114 * small_arr[:, :, 2]
        if float(np.mean((s_sat >= 28) & (s_lum < 160))) >= 0.04:
            arr = np.asarray(rgb, dtype=np.int16)
            sat_m = arr.max(axis=2) - arr.min(axis=2)
            lum_m = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
            colored_bg = (sat_m >= 26) & (lum_m < 170)
            bh = max(1, h // 8)
            bw = max(1, w // 8)
            c_small = Image.fromarray((colored_bg.astype(np.uint8) * 255)).resize((bw, bh), Image.BILINEAR)
            c_mask = np.asarray(c_small.resize((w, h), Image.NEAREST)) >= 64
            gr_arr = np.asarray(gray, dtype=np.uint8).copy()
            inv_region = (255 - gr_arr[c_mask]).astype(np.uint8)
            if inv_region.size > 100:
                lo_v, hi_v = np.percentile(inv_region, [2, 98])
                if hi_v > lo_v + 15:
                    inv_region = np.clip((inv_region.astype(np.float32) - lo_v) * (255.0 / (hi_v - lo_v)), 0, 255).astype(np.uint8)
            gr_arr[c_mask] = inv_region
            return ImageOps.autocontrast(Image.fromarray(gr_arr, mode="L"))
    except Exception:
        pass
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

    # Deterministic slight-tilt scan alignment (e.g. SEARL FY2024 0.5-deg tilted scans where right-hand numbers sit
    # 5-10pt ABOVE the left-hand label): pair (right-only numeric row) immediately followed within 10.5pt by
    # (left-only alpha label row) ONLY when >=4 such alternating pairs prove a consistent page tilt!
    def _is_right_num_only(rw: List[Tuple[float, float, float, float, str]]) -> bool:
        if not rw:
            return False
        has_fin = any(parse_number(w[4]) is not None and ("," in w[4] or len(re.sub(r"\D", "", w[4])) >= 3) for w in rw)
        has_left_alpha = any(w[0] < 220.0 and any(c.isalpha() for c in w[4]) and len(w[4]) >= 3 for w in rw)
        return has_fin and not has_left_alpha and min(w[0] for w in rw) >= 180.0

    def _is_left_alpha_only(rw: List[Tuple[float, float, float, float, str]]) -> bool:
        if not rw:
            return False
        has_alpha = any(any(c.isalpha() for c in w[4]) and len(w[4]) >= 3 for w in rw)
        has_fin = any(parse_number(w[4]) is not None and ("," in w[4] or len(re.sub(r"\D", "", w[4])) >= 4) for w in rw)
        return has_alpha and not has_fin and min(w[0] for w in rw) < 220.0

    tilt_pairs = sum(
        1
        for k in range(len(rows) - 1)
        if _is_right_num_only(rows[k])
        and _is_left_alpha_only(rows[k + 1])
        and 0.0 < (rows[k + 1][0][1] - rows[k][0][1]) <= 10.5
        and max(w[2] for w in rows[k + 1]) < min(w[0] for w in rows[k]) + 25.0
    )
    if tilt_pairs >= 4:
        merged_rows: List[List[Tuple[float, float, float, float, str]]] = []
        k = 0
        while k < len(rows):
            if (
                k + 1 < len(rows)
                and _is_right_num_only(rows[k])
                and _is_left_alpha_only(rows[k + 1])
                and 0.0 < (rows[k + 1][0][1] - rows[k][0][1]) <= 10.5
                and max(w[2] for w in rows[k + 1]) < min(w[0] for w in rows[k]) + 25.0
            ):
                merged_rows.append(sorted(rows[k + 1] + rows[k], key=lambda item: item[0]))
                k += 2
            else:
                merged_rows.append(rows[k])
                k += 1
        rows = merged_rows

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
        """Split genuine 2-up landscape book-spread pages (e.g. PPL, HCAR, PRL, MARI) into left and right virtual pages,
        while keeping wide single-page landscape financial tables intact (e.g. OGDC FY2023 where labels sit left and numbers sit right)."""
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
                # Guard: if left half has no multi-digit financial figures AND right half has almost no alphabetic labels,
                # this is a single wide landscape table spanning the full page width — do NOT split it in half!
                l_has_fin_nums = bool(re.search(r"\d{1,3},\d{3}", l_txt))
                r_alpha_words = len(re.findall(r"[A-Za-z]{4,}", r_txt))
                if not l_has_fin_nums and r_alpha_words < 18:
                    raw_text = _nfkc(page.get_text("text"))
                    return [(None, raw_text, cluster_words_into_rows(page))]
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
        prev_view_bs_needs_liab: Optional[Tuple[str, float, str]] = None
        prev_view_cf_needs_tail: Optional[Tuple[str, float, str]] = None
        detected_interim = self.is_interim
        max_cols = 4 if self.is_interim else 3

        # Cache page text once (avoids reading PyMuPDF page text twice during pre-scan + main loop)
        page_texts: List[str] = [_nfkc(doc[i].get_text("text")) for i in range(n_pages)]
        pdf_has_explicit_consolidated_stmt = False
        for _raw_t in page_texts:
            _pt = _normalize_basis_text(re.sub(r"\s+", " ", _raw_t).lower())
            if any(
                k in _pt
                for k in (
                    "consolidated statement of financial position",
                    "consolidated statement of profit or loss",
                    "consolidated statement of cash flows",
                    "consolidated condensed interim statement",
                    "condensed consolidated interim statement",
                    "condensed interim consolidated statement",
                )
            ):
                pdf_has_explicit_consolidated_stmt = True
                break

        for i in range(n_pages):
            page = doc[i]
            full_raw = page_texts[i]
            if len(full_raw.strip()) < 80:
                continue
            fl = _normalize_basis_text(re.sub(r"\s+", " ", full_raw).lower())
            # Track financial statement section basis ONLY from explicit auditor report / section divider headings
            if "auditor" in fl[:350] or (len(full_raw.strip()) < 500 and "financial statements" in fl):
                if "unconsolidated financial statements" in fl[:450] or "audit of the unconsolidated" in fl[:450]:
                    running_basis = "UNCONSOLIDATED"
                elif "consolidated financial statements" in fl[:450] or "audit of the consolidated" in fl[:450]:
                    running_basis = "CONSOLIDATED"

            for clip, view_text, rows in self._split_virtual_views(page):
                if len(view_text.strip()) < 80 or not rows:
                    continue

                # Selectively OCR garbled CMap, corrupted embedded-OCR, or image-backed table pages (native header-only text + embedded table image)
                used_ocr_fallback = False
                vl = re.sub(r"\s+", " ", _normalize_basis_text(_nfkc(view_text).lower()))
                _is_image_backed_stmt = (
                    len(view_text.strip()) < 360
                    and len(page.get_images()) > 0
                    and len(re.findall(r"\d[\d,]{3,}", view_text)) < 3
                )
                if enable_ocr_fallback and (_is_garbled_text(view_text) or _is_image_backed_stmt):
                    if any(k in vl for k in ("statement of financial position", "statement of profit", "statement of cash", "balance sheet", "profit and loss", "cash flow statement", "cash flows from operating", "cash generated from operations")):
                        ocr_dpi = 400 if _is_image_backed_stmt else 300
                        pix = page.get_pixmap(dpi=ocr_dpi, clip=clip) if clip is not None else page.get_pixmap(dpi=ocr_dpi)
                        ocr_txt, ocr_rows = _ocr_pixmap_to_word_rows(pix, dpi=ocr_dpi, psm=6)
                        if ocr_rows and ("statement of" in ocr_txt.lower() or "total assets" in ocr_txt.lower() or "cash flow" in ocr_txt.lower() or "profit" in ocr_txt.lower()):
                            view_text = ocr_txt
                            rows = ocr_rows
                            used_ocr_fallback = True
                            vl = re.sub(r"\s+", " ", _normalize_basis_text(_nfkc(view_text).lower()))

                if not detected_interim and "annual" not in self.filename.lower() and "condensed interim" in vl[:450]:
                    detected_interim = True
                    max_cols = 4

                vl_norm = re.sub(r"\s*[-–—]\s*", "-", vl)
                top_text = " ".join(" ".join(w[4] for w in r) for r in rows[:14])
                stmt_type, basis = detect_statement_header(top_text, full_page_text=view_text)

                # Handle 2-up landscape BS / CF continuation BEFORE structural fallback so right-hand half-spreads
                # (e.g. MARI FY2024 p.171 Consolidated BS Assets half) inherit the left-hand half's basis cleanly!
                if stmt_type is None and prev_view_bs_needs_assets is not None:
                    if (
                        ("non-current assets" in vl_norm or "non current assets" in vl_norm or "current assets" in vl_norm)
                        and any(k in vl for k in ("property, plant", "operating fixed assets", "fixed assets", "total assets", "cash and bank", "cash and cash equivalents", "stores", "trade debts"))
                        and not any(ex in vl[:500] for ex in ("statement of profit", "notes to", "vertical analysis", "horizontal analysis", "six years", "ten years", "summary of"))
                    ):
                        stmt_type = "BS"
                        basis = prev_view_bs_needs_assets[0]
                elif stmt_type is None and prev_view_bs_needs_liab is not None:
                    if (
                        any(k in vl_norm for k in ("equity and liabilities", "non-current liabilities", "non current liabilities", "current liabilities", "share capital and reserves", "total liabilities"))
                        and not any(ex in vl[:500] for ex in ("statement of profit", "statement of cash", "statement of changes in equity", "notes to", "vertical analysis", "horizontal analysis"))
                    ):
                        stmt_type = "BS"
                        basis = prev_view_bs_needs_liab[0]
                elif stmt_type is None and prev_view_cf_needs_tail is not None:
                    if (
                        any(k in vl_norm for k in ("financing activit", "investing activit", "cash and cash equivalents at", "cash and cash equivalents - at", "cash and cash equivalents – at"))
                        and not any(ex in vl[:500] for ex in ("statement of profit", "statement of financial position", "statement of changes in equity", "notes to", "vertical analysis", "horizontal analysis"))
                    ):
                        stmt_type = "CF"
                        basis = prev_view_cf_needs_tail[0]
                prev_view_bs_needs_assets = None
                prev_view_bs_needs_liab = None
                prev_view_cf_needs_tail = None

                if stmt_type is None:
                    stmt_type, basis = _detect_structural_statement(rows, view_text, inherited_basis=running_basis, max_cols=max_cols)
                elif basis == "UNCONSOLIDATED" and "unconsolidated" not in vl and "separate financial" not in vl:
                    # Respect explicit footer wording ("form an integral part of these financial statements" = unconsolidated;
                    # "these consolidated financial statements" = consolidated). Never let running_basis hijack an
                    # explicit standalone-title Unconsolidated statement when explicit Consolidated pages exist in the PDF!
                    if any(
                        k in vl
                        for k in (
                            "these consolidated financial statements",
                            "these consolidated condensed interim",
                            "these condensed interim consolidated",
                            "these condensed consolidated interim",
                            "consolidated statement of",
                            "consolidated condensed interim",
                            "condensed consolidated interim",
                            "condensed interim consolidated",
                        )
                    ):
                        basis = "CONSOLIDATED"
                    elif "these financial statements" in vl or "these condensed interim financial statements" in vl:
                        basis = "UNCONSOLIDATED"
                    elif not pdf_has_explicit_consolidated_stmt and "consolidated" not in vl[:400]:
                        basis = running_basis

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
                parsed = parse_period_end(view_text, self.fye_month_hint, is_interim=detected_interim)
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
                            and not any(ex in nl[:500] for ex in ("statement of profit", "notes to", "vertical analysis", "horizontal analysis", "six years", "ten years", "summary of"))
                        ):
                            next_rows = cluster_words_into_rows(next_pg)
                            next_ycols = _find_year_columns(next_rows, max_cols=max_cols)
                            if 0 <= len(next_ycols) <= max_cols and re.search(r"\d[\d,]{3,}", next_raw):
                                matched_pages.append((i + 2, "BS", basis, detect_scale(next_raw), method, next_rows, max(len(next_ycols), n_cols), pg_ped))
                elif stmt_type == "BS" and ("total assets" in vl or "non-current assets" in vl_norm or "non current assets" in vl_norm) and (
                    not any(k in vl_norm for k in ("total equity", "total liabilities", "net assets", "represented by"))
                    or (not re.search(r"(?<!non-)current liabilities", vl_norm) and "total equity and liabilities" not in vl_norm and "total liabilities and equity" not in vl_norm and "net assets" not in vl_norm and "represented by" not in vl_norm)
                ):
                    if clip is not None:
                        prev_view_bs_needs_liab = (basis, scale, method)
                    elif i + 1 < n_pages:
                        next_pg = doc[i + 1]
                        next_raw = _nfkc(next_pg.get_text("text"))
                        nl = next_raw.lower()
                        nl_norm = re.sub(r"\s*[-–—]\s*", "-", nl)
                        if (
                            any(k in nl_norm for k in ("equity and liabilities", "non-current liabilities", "non current liabilities", "current liabilities", "share capital and reserves", "total liabilities"))
                            and not any(ex in nl[:500] for ex in ("statement of profit", "statement of cash", "statement of changes in equity", "notes to", "vertical analysis", "horizontal analysis"))
                        ):
                            next_rows = cluster_words_into_rows(next_pg)
                            next_ycols = _find_year_columns(next_rows, max_cols=max_cols)
                            if 0 <= len(next_ycols) <= max_cols and re.search(r"\d[\d,]{3,}", next_raw):
                                matched_pages.append((i + 2, "BS", basis, detect_scale(next_raw), method, next_rows, max(len(next_ycols), n_cols), pg_ped))
                elif stmt_type == "CF" and not any(
                    k in vl_norm for k in ("at the end of", "at end of", "end of the year", "end of year", "end of the period", "end of period")
                ):
                    if clip is not None:
                        prev_view_cf_needs_tail = (basis, scale, method)
                    elif i + 1 < n_pages:
                        next_pg = doc[i + 1]
                        next_raw = _nfkc(next_pg.get_text("text"))
                        nl = next_raw.lower()
                        nl_norm = re.sub(r"\s*[-–—]\s*", "-", nl)
                        if (
                            any(k in nl_norm for k in ("financing activit", "investing activit", "cash and cash equivalents at", "cash and cash equivalents-at"))
                            and not any(ex in nl[:500] for ex in ("statement of profit", "statement of financial position", "statement of changes in equity", "notes to", "vertical analysis", "horizontal analysis"))
                        ):
                            next_rows = cluster_words_into_rows(next_pg)
                            next_ycols = _find_year_columns(next_rows, max_cols=max_cols)
                            if 0 <= len(next_ycols) <= max_cols and re.search(r"\d[\d,]{3,}", next_raw):
                                matched_pages.append((i + 2, "CF", basis, scale, method, next_rows, max(len(next_ycols), n_cols), pg_ped))

        if not matched_pages:
            return []

        file_interim_ped = extract_period_end_from_filename(self.filename) if detected_interim else None
        inferred_interim_ped: Optional[str] = None
        if detected_interim and not file_interim_ped:
            non_fye_peds = [
                mp[7] for mp in matched_pages
                if mp[7] and re.match(r"^20\d{2}-\d{2}-\d{2}$", mp[7]) and int(mp[7][5:7]) != self.fye_month_hint
            ]
            if non_fye_peds:
                inferred_interim_ped = max(set(non_fye_peds), key=lambda d: (non_fye_peds.count(d), d))
        effective_interim_ped = file_interim_ped or inferred_interim_ped
        if effective_interim_ped:
            period_end_date = effective_interim_ped
            fiscal_year = int(effective_interim_ped[:4])
        elif period_end_date is None:
            last_day = calendar.monthrange(fiscal_year, self.fye_month_hint)[1]
            period_end_date = f"{fiscal_year}-{self.fye_month_hint:02d}-{last_day:02d}"

        # Group contiguous pages into clusters; allow multiple non-contiguous clusters per (basis, stmt_type)
        clusters: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for pg_num, stmt_type, basis, scale, method, rows, n_ycols, pg_ped in matched_pages:
            if effective_interim_ped:
                # Never let a comparative audited FYE BS column override the interim filing period end (e.g. DGKC Q1)
                if not pg_ped or int(pg_ped[5:7]) == self.fye_month_hint:
                    pg_ped = effective_interim_ped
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
        # Companion BS/CF scale inheritance when a PL page omits its unit header or prints only EPS 'Rupees' (e.g. GAL FY24/25)
        bs_scale_ref: Dict[Tuple[str, int, str], Tuple[float, float]] = {}
        for st in results:
            if st.statement_type == "BS" and st.validation_status == "VERIFIED" and st.reporting_scale >= 1000.0:
                ta_li = next((li for li in st.line_items if li.concept_code == "total_assets" and li.reported_value > 0), None)
                if ta_li:
                    bs_scale_ref[(st.basis, st.fiscal_year, st.period_type)] = (st.reporting_scale, ta_li.reported_value)
        for st in results:
            if st.statement_type == "PL" and st.reporting_scale == 1.0:
                ref = bs_scale_ref.get((st.basis, st.fiscal_year, st.period_type))
                if ref:
                    bs_sc, raw_ta = ref
                    rev_li = next((li for li in st.line_items if li.concept_code in ("turnover_net", "total_bank_income") and abs(li.reported_value) > 0), None)
                    if rev_li and 0.03 <= (abs(rev_li.reported_value) / raw_ta) <= 30.0:
                        st.reporting_scale = bs_sc
                        st.reported_unit = scale_to_reported_unit(bs_sc)
                        st.audit_notes = (st.audit_notes + "; " if st.audit_notes else "") + f"Scale {int(bs_sc)}x inherited from companion VERIFIED BS (PL header omitted / EPS-only Rupees)"
        if not detected_interim:
            self._backfill_cf_da_from_notes(doc, results)
        return results

    def _backfill_cf_da_from_notes(self, doc: fitz.Document, results: List[ExtractedStatement]) -> None:
        """
        Extract verified non-cash Depreciation & Amortisation from Notes inside the SAME PDF
        when absent on the face of the Cash Flow Statement:
        1) Indirect-method 'Cash generated from / (used in) operations' reconciliation note
           (supports mid-page note starts, 2-page continuations, and indented 'Depreciation / amortization on:' sub-rows).
        2) Direct-method fallback (e.g. E&P): Operating Segments / Depreciation Allocation note
           explicitly reporting verbatim 'Depreciation and amortisation' summary rows.
        Every extracted value carries exact page_number, raw_value_text, bbox, value_origin
        ('REPORTED' for single verbatim cell; 'DERIVED' with component JSON for multi-line sums).
        """
        missing_cf = [
            st for st in results
            if st.statement_type == "CF"
            and not any(li.concept_code == "depreciation_amortisation" for li in st.line_items)
        ]
        if not missing_cf:
            return

        target_years = {st.fiscal_year for st in missing_cf}
        # Collect ALL candidate note entries with page numbers so each CF statement matches the NEAREST
        # note AFTER its own CF pages in the SAME consolidation section (prevents Unconsolidated <-> Consolidated leakage!).
        note_da_candidates: List[Dict[str, Any]] = []
        running_basis = "UNCONSOLIDATED"
        cf_expected_scale_by_basis: Dict[str, float] = {}
        for st in missing_cf:
            cf_expected_scale_by_basis.setdefault(st.basis, float(st.reporting_scale or 1000.0))

        # Section boundary map: earliest non-REJECTED primary statement page for each basis
        # (never let a stray REJECTED misclassified table page truncate real Notes, e.g. EFERT FY2025 p.182 vs Note 39 p.186!)
        basis_start_page: Dict[str, int] = {}
        for st in results:
            if st.page_numbers and st.validation_status != "REJECTED":
                p_min = min(st.page_numbers)
                if st.basis not in basis_start_page or p_min < basis_start_page[st.basis]:
                    basis_start_page[st.basis] = p_min

        cfo_note_trigger_re = re.compile(
            r"(?:cash\s+(?:generated\s+from|used\s+in|utili[sz]ed\s+in)(?:\s*/\s*\([^)]{1,25}\))?\s+operations"
            r"|adjustments?\s+for\s+non[\s-]?cash"
            r"|adjustments?\s+for\s*:"
            r"|(?:profit|loss)\s*(?:/\s*\((?:loss|profit)\))?\s+before\s+(?:income\s+)?(?:tax|lev))",
            re.IGNORECASE,
        )
        cfo_title_row_re = re.compile(
            r"cash\s+(?:generated\s+from|used\s+in|utili[sz]ed\s+in)(?:\s*/\s*\([^)]{1,25}\))?\s+operations"
            r"|adjustments?\s+for\s+non[\s-]?cash",
            re.IGNORECASE,
        )

        def _find_ycols_from_row(rows_list: List[List[Tuple[float, float, float, float, str]]], start_idx: int) -> Tuple[Dict[int, float], int]:
            """Find year-column x-centers starting near start_idx (supports mid-page CFO notes)."""
            for window in (rows_list[max(0, start_idx - 3):start_idx + 18], rows_list[:20]):
                yc = _find_year_columns(window, max_cols=3)
                if len(yc) >= 2 and (set(yc.keys()) & target_years):
                    return yc, start_idx
            return {}, start_idx

        def _infer_page_basis(page_fl: str, view_vl: str, current_running: str) -> str:
            for blob in (view_vl[:450], view_vl[-500:], page_fl[:450], page_fl[-500:]):
                nb = _normalize_basis_text(blob)
                if "unconsolidated" in nb or "separate financial" in nb:
                    return "UNCONSOLIDATED"
                if "consolidated financial statements" in nb or "consolidated statement" in nb:
                    return "CONSOLIDATED"
            return current_running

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
            if "depreciation" not in fl and "amortisation" not in fl and "amortization" not in fl:
                continue
            if not cfo_note_trigger_re.search(fl):
                continue
            if any(ex in fl[:500] for ex in ("six years", "ten years", "horizontal analysis", "vertical analysis", "summary of significant accounting")):
                continue

            for _, view_text, rows in self._split_virtual_views(page):
                vl = view_text.lower()
                if "depreciation" not in vl and "amortisation" not in vl and "amortization" not in vl:
                    continue
                if not cfo_note_trigger_re.search(vl):
                    continue

                cfo_start_idx = 0
                has_explicit_cfo_title = False
                for ri, r in enumerate(rows):
                    rtxt_row = " ".join(w[4] for w in r)
                    if cfo_title_row_re.search(rtxt_row):
                        cfo_start_idx = ri
                        has_explicit_cfo_title = True
                        break
                # Priority 0: explicit 'Cash generated from operations' / 'Adjustments for non-cash' note;
                # Priority 1: secondary profit-before-tax reconciliation note (prevents Admin/COGS expense notes
                # from beating the dedicated CFO reconciliation note later in the PDF, e.g. SYS FY2022 p.235 vs p.240).
                cfo_priority = 0 if has_explicit_cfo_title else 1

                ycols, _ = _find_ycols_from_row(rows, cfo_start_idx)
                if len(ycols) < 2 or not (set(ycols.keys()) & target_years):
                    continue

                v_basis = _infer_page_basis(fl, vl, running_basis)
                note_scale = detect_scale(view_text)
                # Guard: when a Note page has NO explicit '000 header and only triggers 1.0 from an EPS/text "Rupees" block,
                # inherit the CF statement's reporting scale if the CF statement is in thousands (e.g. GHNI p.152, ENGROH p.156).
                exp_sc = cf_expected_scale_by_basis.get(v_basis, 1000.0)
                if note_scale == 1.0 and exp_sc >= 1000.0 and not re.search(r"\(in\s+rupees\)|amount\s+in\s+rupees", vl):
                    if "earnings per share" in vl or "----rupees----" in re.sub(r"\s+", "", vl) or "....rupees...." in re.sub(r"\s+", "", vl) or not _SCALE_EXACT_RE.search(vl[max(0, vl.find("cash generated") - 100):]):
                        note_scale = exp_sc

                sorted_y = sorted(ycols.keys(), reverse=True)
                def_yr = sorted_y[0]

                yr_cands: Dict[int, List[Tuple[bool, str, float, Optional[str], List[float], int]]] = {y: [] for y in sorted_y}
                da_subhdr_active = False
                for r in rows[cfo_start_idx:]:
                    lbl, vals_yr, _, bx = _split_row_label_and_numbers(r, ycols, def_yr)
                    ll = lbl.lower().strip(" .:-–—•") if lbl else ""
                    if not vals_yr:
                        if re.search(r"depreciation\s*(?:/|&|and)?\s*(?:amorti[sz]ation)?\s*(?:on|of)\s*:?$", ll):
                            da_subhdr_active = True
                        elif any(stop in ll for stop in ("working capital changes", "effect on cash flow", "change in working capital")):
                            da_subhdr_active = False
                            if any(yr_cands.values()):
                                break
                        continue
                    if not lbl:
                        continue
                    if any(stop in ll for stop in ("working capital changes", "effect on cash flow", "change in working capital", "cash generated from operations", "cash (used in) / generated from operations")):
                        if any(yr_cands.values()):
                            break
                    eff_lbl = lbl
                    if da_subhdr_active:
                        ll_c = ll.strip(" -–—•")
                        if any(
                            k in ll_c
                            for k in (
                                "operating fixed assets", "property, plant and equipment", "property and equipment",
                                "right-of-use", "right of use", "intangible", "investment propert",
                                "development and production", "oil and gas",
                            )
                        ) and not any(b in ll_c for b in ("disposal", "gain", "loss", "written off", "impairment", "grant", "sale")):
                            eff_lbl = f"Depreciation / amortization on {ll_c}"
                        else:
                            da_subhdr_active = False

                    mapped = _map_label(eff_lbl, "CF")
                    if mapped != "depreciation_amortisation":
                        continue
                    eff_ll = eff_lbl.lower()
                    is_comb = any(k in eff_ll for k in ("depreciation and amort", "depreciation & amort", "depreciation, depletion and amort"))
                    for yk, (rv, raw_t, pv, _) in vals_yr.items():
                        if yk not in yr_cands:
                            continue
                        use_v = abs(pv) if (pv is not None and abs(pv) > abs(rv) * 50) else abs(rv)
                        if note_scale >= 1000.0 and 0 < use_v < 100.0:
                            continue
                        if note_scale == 1.0 and 0 < use_v < 50_000.0:
                            continue
                        yr_cands[yk].append((is_comb, eff_lbl, use_v, raw_t, bx, p_idx + 1))

                for yk, clist in yr_cands.items():
                    if not clist:
                        continue
                    comb = [c for c in clist if c[0]]
                    comps = [c for c in clist if not c[0]]
                    comp_s = sum(c[2] for c in comps)
                    if comb and (not comps or max(c[2] for c in comb) >= 0.85 * comp_s):
                        best_c = max(comb, key=lambda c: c[2])
                        tot_v, lbl_str, r_txt, bx_use, pg_use = best_c[2], best_c[1], best_c[3], best_c[4], best_c[5]
                        v_origin = "REPORTED"
                        ev_str = None
                    else:
                        seen_p: set[Tuple[str, float]] = set()
                        ded: List[Tuple[str, float, Optional[str], List[float], int]] = []
                        for _, lb, vv, rt, bx_i, pg_i in clist:
                            pk = (lb.strip().lower(), round(vv, 2))
                            if pk not in seen_p:
                                seen_p.add(pk)
                                ded.append((lb, vv, rt, bx_i, pg_i))
                        tot_v = sum(x[1] for x in ded)
                        pg_use = ded[0][4]
                        bx_use = ded[0][3]
                        if len(ded) == 1:
                            lbl_str = ded[0][0]
                            r_txt = ded[0][2]
                            v_origin = "REPORTED"
                            ev_str = None
                        else:
                            lbl_str = (" + ".join(x[0] for x in ded))[:220]
                            r_txt = f"derived(sum:{len(ded)} lines)"
                            v_origin = "DERIVED"
                            ev_str = _build_derived_evidence(
                                formula="sum(cfo_note_da_components)",
                                components=[
                                    {
                                        "label": x[0],
                                        "raw_value_text": x[2],
                                        "reported_value": x[1],
                                        "page_number": x[4],
                                        "bbox": x[3],
                                    }
                                    for x in ded
                                ],
                                source_section="CFO_NOTE",
                            )
                    pkr_val = tot_v * note_scale
                    if pkr_val >= 500_000.0:
                        note_da_candidates.append({
                            "basis": v_basis,
                            "fy": yk,
                            "priority": cfo_priority,  # Explicit CFO Note (0) > generic PBT Note (1) > Segment Note (2)
                            "raw_tot": tot_v,
                            "n_scale": note_scale,
                            "n_lbl": f"{lbl_str} (CFO Note)",
                            "n_pg": pg_use,
                            "raw_value_text": r_txt,
                            "bbox": bx_use,
                            "value_origin": v_origin,
                            "evidence": ev_str,
                        })

        # Pass 2: Direct-method CF fallback (Operating Segments summary note inside SAME PDF)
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
            if "depreciation and amorti" not in fl:
                continue
            if not any(k in fl for k in ("operating segment", "segment results", "segment information", "reportable segment")):
                continue
            if any(ex in fl[:500] for ex in ("six years", "ten years", "horizontal analysis", "vertical analysis")):
                continue

            page_basis = _infer_page_basis(fl, fl, running_basis)
            for _, view_text, rows in self._split_virtual_views(page):
                vl = view_text.lower()
                if "depreciation and amorti" not in vl:
                    continue
                v_basis = _infer_page_basis(fl, vl, page_basis)
                note_scale = detect_scale(view_text)
                active_yr: Optional[int] = None
                total_x: Optional[float] = None
                for r in rows:
                    row_txt = " ".join(w[4] for w in r)
                    rl = row_txt.lower()
                    for x0, _, x1, _, wt in r:
                        if wt.strip().lower() == "total":
                            total_x = (x0 + x1) / 2.0
                    m_yr = re.search(r"year\s+ended.{0,25}(20[12]\d)", rl)
                    if m_yr:
                        cand_y = int(m_yr.group(1))
                        if cand_y in target_years:
                            active_yr = cand_y
                        continue
                    if active_yr is None:
                        continue
                    if "depreciation and amorti" in rl and "excluding" not in rl and "accumulated" not in rl:
                        if total_x is None:
                            continue
                        nums = []
                        for x0, y0, x1, y1, wt in r:
                            rv_i, pv_i, _ = parse_number_with_audit(wt)
                            if rv_i is not None and abs(rv_i) >= 100.0:
                                nums.append(((x0 + x1) / 2.0, abs(pv_i if pv_i is not None else rv_i), wt))
                        if not nums:
                            continue
                        chosen_n = min(nums, key=lambda n: abs(n[0] - total_x))
                        # Strict alignment & completeness guard: token must sit under Total column AND
                        # cannot be smaller than an individual segment charge on the same row (e.g. SAZEW p.75).
                        if abs(chosen_n[0] - total_x) > 75.0:
                            continue
                        if chosen_n[1] < max(n[1] for n in nums) * 0.99:
                            continue
                        bx_seg = [
                            round(min(w[0] for w in r), 1),
                            round(min(w[1] for w in r), 1),
                            round(max(w[2] for w in r), 1),
                            round(max(w[3] for w in r), 1),
                        ]
                        if chosen_n[1] * note_scale >= 500_000.0:
                            note_da_candidates.append({
                                "basis": v_basis,
                                "fy": active_yr,
                                "priority": 2,
                                "raw_tot": chosen_n[1],
                                "n_scale": note_scale,
                                "n_lbl": "Depreciation and amortisation (Segment Note)",
                                "n_pg": p_idx + 1,
                                "raw_value_text": chosen_n[2],
                                "bbox": bx_seg,
                                "value_origin": "REPORTED",
                                "evidence": None,
                            })

        # Pass 3: Direct-method E&P / Industrial Operating & Administrative Expense Notes fallback
        # (ONLY used when Pass 1 CFO reconciliation note AND Pass 2 Segment note found no D&A for that CF!)
        # Captures audited expense-schedule D&A lines (e.g. PPL Consolidated Note 27/30: Depreciation +
        # Amortisation of decommissioning assets + Amortisation of D&P assets + ROUA/Intangibles amortisation).
        still_need_p3 = [
            st for st in missing_cf
            if not any(
                c["fy"] == st.fiscal_year
                and c["n_pg"] > (max(st.page_numbers) if st.page_numbers else 0)
                and c["n_pg"] < min([p for b, p in basis_start_page.items() if b != st.basis and p > (max(st.page_numbers) if st.page_numbers else 0)] or [10**9])
                for c in note_da_candidates
            )
        ]
        if still_need_p3:
            p3_targets = {st.fiscal_year for st in still_need_p3}
            # Collect per-(section_idx, basis, fy) D&A expense components across Operating Expenses & Admin Expenses notes;
            # keep PPE allocation fallback separate so OpEx+Admin D&A NEVER double-counts PPE allocation (e.g. MARI FY2024 p.185 vs p.188)!
            p3_components: Dict[Tuple[str, int, int], List[Tuple[str, float, str, List[float], int, float]]] = {}
            p3_alloc_fallback: Dict[Tuple[str, int, int], List[Tuple[str, float, str, List[float], int, float]]] = {}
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
                if not any(k in fl for k in ("amortisation of d&p", "amortization of d&p", "amortization and reversal of provision for decommissioning", "amortisation and reversal of provision for decommissioning", "depreciation charge has been allocated", "operating expenses", "operating and administrative expenses", "administrative expenses")):
                    continue
                if "depreciation" not in fl and "amortisation" not in fl and "amortization" not in fl:
                    continue
                if any(ex in fl[:500] for ex in ("six years", "ten years", "horizontal analysis", "vertical analysis", "summary of significant accounting")):
                    continue

                # Determine which missing_cf section window this page falls into (strictly AFTER CF and BEFORE next basis section!)
                matching_st_bases: List[Tuple[str, int]] = []
                for st_m in still_need_p3:
                    p_cf_m = max(st_m.page_numbers) if st_m.page_numbers else 0
                    oth = [p for b, p in basis_start_page.items() if b != st_m.basis and p > p_cf_m]
                    sec_end = min(oth) if oth else 10**9
                    if p_cf_m < (p_idx + 1) < sec_end:
                        if (st_m.basis, p_cf_m) not in matching_st_bases:
                            matching_st_bases.append((st_m.basis, p_cf_m))
                if not matching_st_bases:
                    continue

                for _, view_text, rows in self._split_virtual_views(page):
                    vl = view_text.lower()
                    if "depreciation" not in vl and "amortisation" not in vl and "amortization" not in vl:
                        continue
                    note_scale = detect_scale(view_text)
                    # Check if view contains Operating Expenses / Administrative Expenses schedule with D&A lines
                    has_opex_da = (
                        any(k in vl for k in ("operating expenses", "operating and administrative expenses", "administrative expenses"))
                        and any(k in vl for k in ("amortisation of d&p", "amortization of d&p", "amortisation of decommissioning", "amortization of decommissioning", "amortization and reversal of provision for decommissioning", "amortisation and reversal of provision for decommissioning", "depreciation of roua", "amortisation of intangible"))
                    )
                    has_alloc_da = (not has_opex_da) and ("depreciation charge has been allocated as follows" in vl)
                    if not (has_opex_da or has_alloc_da):
                        continue

                    if has_opex_da:
                        # Find Operating Expenses / Admin Expenses section rows and extract ONLY exact D&A rows
                        in_exp_note = False
                        ycols_p3: Dict[int, float] = {}
                        for ri, r in enumerate(rows):
                            rtxt = " ".join(w[4] for w in r)
                            rl = rtxt.lower().strip()
                            if re.search(r"\b(?:operating(?:\s+and\s+administrative)?\s+expenses|administrative\s+expenses)\b", rl) and len(rl) < 65:
                                in_exp_note = True
                                yc_try, _ = _find_ycols_from_row(rows, ri)
                                if len(yc_try) >= 2:
                                    ycols_p3 = yc_try
                                elif not ycols_p3:
                                    ycols_p3 = _find_year_columns(rows[:22], max_cols=3)
                                continue
                            if in_exp_note and re.match(r"^\d+\.\s+[a-z]", rl) and not any(k in rl for k in ("operating expenses", "operating and administrative expenses", "administrative expenses")):
                                in_exp_note = False
                                continue
                            if not in_exp_note or len(ycols_p3) < 2:
                                continue
                            def_y3 = max(ycols_p3.keys())
                            lbl3, vals3, _, bx3 = _split_row_label_and_numbers(r, ycols_p3, def_y3)
                            if not lbl3 or not vals3:
                                continue
                            ll3 = lbl3.lower().strip(" .:-–—•")
                            is_da_exp = (
                                ll3 == "depreciation"
                                or re.match(r"^depreciation\s*[-–—(]?\s*note", ll3) is not None
                                or any(
                                    k in ll3
                                    for k in (
                                        "amortisation of decommissioning",
                                        "amortization of decommissioning",
                                        "amortization and reversal of provision for decommissioning",
                                        "amortisation and reversal of provision for decommissioning",
                                        "amortisation of d&p",
                                        "amortization of d&p",
                                        "depreciation of roua",
                                        "amortisation of intangible",
                                        "amortization of intangible",
                                    )
                                )
                            )
                            if not is_da_exp:
                                continue
                            for yk, (rv3, rt3, pv3, _) in vals3.items():
                                if yk not in p3_targets:
                                    continue
                                uv3 = abs(pv3) if (pv3 is not None and abs(pv3) > abs(rv3) * 50) else abs(rv3)
                                if note_scale >= 1000.0 and uv3 < 100.0:
                                    continue
                                for mb, m_cfp in matching_st_bases:
                                    p3_components.setdefault((mb, m_cfp, yk), []).append((lbl3, uv3, rt3, bx3, p_idx + 1, note_scale))
                    elif has_alloc_da:
                        # E&P PPE Note "The depreciation charge has been allocated as follows:" (fallback only if no OpEx D&A note)
                        alloc_start = 0
                        for ri, r in enumerate(rows):
                            if "depreciation charge has been allocated" in " ".join(w[4] for w in r).lower():
                                alloc_start = ri
                                break
                        yc_a, _ = _find_ycols_from_row(rows, alloc_start)
                        if len(yc_a) >= 2 and (set(yc_a.keys()) & p3_targets):
                            def_ya = max(yc_a.keys())
                            exp_sc_a = cf_expected_scale_by_basis.get(matching_st_bases[0][0], 1000.0)
                            sc_a = note_scale if note_scale >= 1000.0 else exp_sc_a
                            seen_alloc_lines = 0
                            for r in rows[alloc_start + 1 : alloc_start + 14]:
                                lbl_a, vals_a, _, bx_a = _split_row_label_and_numbers(r, yc_a, def_ya)
                                if not vals_a:
                                    continue
                                # Skip year header rows like '2024  2023'
                                if all(1990 <= abs(v[0]) <= 2035 and abs(v[0] - round(v[0])) < 1e-6 for v in vals_a.values()):
                                    continue
                                if lbl_a:
                                    if re.match(r"^\d+\.\d+", lbl_a):
                                        break
                                    seen_alloc_lines += 1
                                    continue
                                if seen_alloc_lines >= 1:
                                    for yk, (rva, rta, pva, _) in vals_a.items():
                                        if yk not in p3_targets:
                                            continue
                                        uva = abs(pva) if (pva is not None and abs(pva) > abs(rva) * 50) else abs(rva)
                                        if uva * sc_a >= 500_000.0:
                                            for mb, m_cfp in matching_st_bases:
                                                p3_alloc_fallback.setdefault((mb, m_cfp, yk), []).append(("Depreciation charge allocated (PPE Note)", uva, rta, bx_a, p_idx + 1, sc_a))
                                    break

            for ak3, av3 in p3_alloc_fallback.items():
                if ak3 not in p3_components:
                    p3_components[ak3] = av3

            for (mb, m_cfp, yk), comp_list in p3_components.items():
                seen_p3: set[Tuple[str, float]] = set()
                ded3: List[Tuple[str, float, str, List[float], int, float]] = []
                for item3 in comp_list:
                    pk3 = (item3[0].strip().lower(), round(item3[1], 2))
                    if pk3 not in seen_p3:
                        seen_p3.add(pk3)
                        ded3.append(item3)
                if not ded3:
                    continue
                sc3 = ded3[0][5]
                tot3 = sum(x[1] for x in ded3)
                if tot3 * sc3 < 500_000.0:
                    continue
                if len(ded3) == 1:
                    lbl3_s = f"{ded3[0][0]} (Expense Note)"
                    rt3_s = ded3[0][2]
                    vo3 = "REPORTED"
                    ev3 = None
                else:
                    lbl3_s = (" + ".join(x[0] for x in ded3))[:220] + " (Expense Note)"
                    rt3_s = f"derived(sum:{len(ded3)} lines)"
                    vo3 = "DERIVED"
                    ev3 = _build_derived_evidence(
                        formula="sum(expense_note_da_components)",
                        components=[
                            {"label": x[0], "raw_value_text": x[2], "reported_value": x[1], "page_number": x[4], "bbox": x[3]}
                            for x in ded3
                        ],
                        source_section="EXPENSE_NOTE",
                    )
                note_da_candidates.append({
                    "basis": mb,
                    "fy": yk,
                    "priority": 3,
                    "raw_tot": tot3,
                    "n_scale": sc3,
                    "n_lbl": lbl3_s,
                    "n_pg": ded3[0][4],
                    "raw_value_text": rt3_s,
                    "bbox": ded3[0][3],
                    "value_origin": vo3,
                    "evidence": ev3,
                })

        for st in missing_cf:
            p_cf_max = max(st.page_numbers) if st.page_numbers else 0
            # Find the start of the NEXT consolidation section (if any) so notes never cross section boundaries
            other_starts = [p for b, p in basis_start_page.items() if b != st.basis and p > p_cf_max]
            section_end_pg = min(other_starts) if other_starts else 10**9

            # Match same-basis candidates strictly AFTER this CF statement and BEFORE the next basis section
            same_sec = [
                c for c in note_da_candidates
                if c["fy"] == st.fiscal_year
                and c["n_pg"] > p_cf_max
                and c["n_pg"] < section_end_pg
                and c["basis"] == st.basis
            ]
            if not same_sec:
                # Fallback: same section page window even if page header omitted basis word
                same_sec = [
                    c for c in note_da_candidates
                    if c["fy"] == st.fiscal_year
                    and c["n_pg"] > p_cf_max
                    and c["n_pg"] < section_end_pg
                ]
            if not same_sec:
                continue
            same_sec.sort(key=lambda c: (c["priority"], c["n_pg"]))
            hit = same_sec[0]
            raw_tot = hit["raw_tot"]
            n_scale = hit["n_scale"]
            n_lbl = hit["n_lbl"]
            n_pg = hit["n_pg"]
            cf_sc = st.reporting_scale or 1000.0
            conv_val = raw_tot * (n_scale / cf_sc)
            cfo_it = next((li for li in st.line_items if li.concept_code in ("net_cash_cfo", "cash_generated_from_operations")), None)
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
                        bbox=hit["bbox"],
                        raw_value_text=hit["raw_value_text"],
                        verification_evidence=hit["evidence"],
                        value_origin=hit["value_origin"],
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

        # Seed candidate page views (page_idx, half_tag: 'FULL'|'L'|'R')
        candidate_views: Dict[Tuple[int, str], Tuple[str, str]] = {}
        legacy_cache = self.ocr_cache_dir / self.ticker / f"{Path(self.filename).stem}_tesseract.json"
        if legacy_cache.exists():
            try:
                leg = json.loads(legacy_cache.read_text(encoding="utf-8"))
                if leg.get("sha256") == self.sha256 and leg.get("ocr_pages"):
                    for p in leg["ocr_pages"]:
                        pidx = int(p["page_number"]) - 1
                        if 0 <= pidx < n_pages and p.get("stmt_type"):
                            candidate_views[(pidx, "FULL")] = (p["stmt_type"], p.get("basis", "UNCONSOLIDATED"))
            except Exception:
                pass

        def _page_view_clips(pg: fitz.Page) -> List[Tuple[str, fitz.Rect]]:
            r = pg.rect
            if r.width > r.height * 1.15 and r.width >= 720.0:
                mid = r.width / 2.0
                return [("L", fitz.Rect(0, 0, mid, r.height)), ("R", fitz.Rect(mid, 0, r.width, r.height))]
            return [("FULL", fitz.Rect(0, 0, r.width, r.height))]

        if not candidate_views:
            # Scan image-only pages directly for short/mixed PDFs; for long scanned annuals use stride-2 across 15%-90%
            # PLUS automatic +1..+7 follow-up after any Independent Auditor's Report page!
            start_idx = max(0, int(n_pages * 0.15))
            end_idx = min(n_pages, int(n_pages * 0.90))
            img_indices = [idx for idx in range(0, n_pages) if len(doc[idx].get_text("text").strip()) < 80]
            if 0 < len(img_indices) <= 24:
                scan_indices = img_indices
            else:
                scan_indices = list(range(start_idx, end_idx, 2))

            crop_jobs: List[Tuple[int, str, Image.Image]] = []
            for idx in scan_indices:
                page = doc[idx]
                for half_tag, vrect in _page_view_clips(page):
                    hclip = fitz.Rect(vrect.x0, vrect.y0, vrect.x1, vrect.y0 + vrect.height * 0.36)
                    pix = page.get_pixmap(dpi=120, clip=hclip)
                    crop_jobs.append((idx, half_tag, _pixmap_to_gray_pil(pix)))

            def _scan_hdr(item: Tuple[int, str, Image.Image]) -> Tuple[int, str, Optional[str], str, str]:
                i_pg, h_tag, pil_img = item
                htxt = _ocr_pil_to_text(pil_img, psm=6)
                st, bas = detect_statement_header(htxt)
                if st is None:
                    # Structural fallback when colored/stylized top statement banner is invisible to OCR (e.g. FFL FY2023)
                    hl = re.sub(r"\s+", " ", htxt).lower()
                    if not any(ex in hl for ex in ("notes to", "independent auditor", "auditors' report", "directors' report", "six years", "ten years", "horizontal analysis", "vertical analysis", "changes in equity")):
                        s_bas = "CONSOLIDATED" if ("consolidated" in hl and "unconsolidated" not in hl) else "UNCONSOLIDATED"
                        if ("as at" in hl) and any(k in hl for k in ("equity and liabilities", "equity & liabilities", "share capital and reserves", "non-current assets", "property, plant and equipment")) and any(k in hl for k in ("rupees", "note", "rs")):
                            st, bas = "BS", s_bas
                        elif any(k in hl for k in ("for the year ended", "for the period ended", "for the nine months", "for the half year", "for the quarter")) and any(k in hl for k in ("revenue from contracts", "cost of sales", "gross profit", "sales - net", "turnover - net")):
                            st, bas = "PL", s_bas
                        elif any(k in hl for k in ("for the year ended", "for the period ended", "for the nine months", "for the half year", "for the quarter")) and "cash flows from operating activities" in hl:
                            st, bas = "CF", s_bas
                return i_pg, h_tag, st, bas, htxt

            hits: List[Tuple[int, str, str, str]] = []
            auditor_pages: List[Tuple[int, str]] = []
            scanned_keys: set[Tuple[int, str]] = {(x[0], x[1]) for x in crop_jobs}
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                for i_pg, h_tag, st, bas, htxt in pool.map(_scan_hdr, crop_jobs):
                    if st:
                        hits.append((i_pg, h_tag, st, bas))
                    else:
                        hl = htxt.lower()
                        if "independent auditor" in hl or "auditor's report" in hl or "auditors' report" in hl:
                            ab = "CONSOLIDATED" if ("consolidated" in hl and "unconsolidated" not in hl) else "UNCONSOLIDATED"
                            auditor_pages.append((i_pg, ab))

            # Build neighbor + post-auditor follow-up scan jobs.
            # PRIORITY ORDER: (1) exact same-page opposite half (L<->R), (2) immediate next page (idx+1) BS/CF continuations,
            # (3) wider +/-2..+3 neighbors (NEVER overwrite higher-priority BS/CF continuations with adjacent PL!).
            extra_scan: Dict[Tuple[int, str], Tuple[Optional[str], str]] = {}
            for idx, h_tag, stmt_type, basis in hits:
                candidate_views[(idx, h_tag)] = (stmt_type, basis)
            for idx, h_tag, stmt_type, basis in hits:
                if h_tag in ("L", "R"):
                    other_h = "R" if h_tag == "L" else "L"
                    if (idx, other_h) not in candidate_views and (idx, other_h) not in extra_scan:
                        extra_scan[(idx, other_h)] = (stmt_type, basis)
            for idx, h_tag, stmt_type, basis in hits:
                if stmt_type in ("BS", "CF") and idx + 1 < n_pages:
                    for nh_tag, _ in _page_view_clips(doc[idx + 1]):
                        if (idx + 1, nh_tag) not in candidate_views and (idx + 1, nh_tag) not in extra_scan:
                            extra_scan[(idx + 1, nh_tag)] = (stmt_type, basis)
            for idx, h_tag, stmt_type, basis in hits:
                for nbr in (idx - 1, idx + 1, idx + 2, idx - 2, idx + 3):
                    if 0 <= nbr < n_pages:
                        for nh_tag, _ in _page_view_clips(doc[nbr]):
                            if (nbr, nh_tag) not in candidate_views and (nbr, nh_tag) not in extra_scan:
                                extra_scan[(nbr, nh_tag)] = (stmt_type, basis)
            for aud_idx, aud_bas in auditor_pages:
                for off in range(1, 8):
                    nbr = aud_idx + off
                    if 0 <= nbr < n_pages:
                        for nh_tag, _ in _page_view_clips(doc[nbr]):
                            if (nbr, nh_tag) not in candidate_views and (nbr, nh_tag) not in extra_scan:
                                extra_scan[(nbr, nh_tag)] = (None, aud_bas)

            if extra_scan:
                nbr_jobs: List[Tuple[int, str, Optional[str], str, Image.Image]] = []
                for (nbr_i, nh_tag), (p_st, p_bas) in sorted(extra_scan.items()):
                    page_n = doc[nbr_i]
                    vmap = dict(_page_view_clips(page_n))
                    vrect = vmap.get(nh_tag, page_n.rect)
                    hclip = fitz.Rect(vrect.x0, vrect.y0, vrect.x1, vrect.y0 + vrect.height * 0.40)
                    npix = page_n.get_pixmap(dpi=120, clip=hclip)
                    nbr_jobs.append((nbr_i, nh_tag, p_st, p_bas, _pixmap_to_gray_pil(npix)))

                def _scan_nbr(item: Tuple[int, str, Optional[str], str, Image.Image]) -> Tuple[int, str, Optional[str], str]:
                    nbr_i, nh_tag, parent_st, parent_bas, pil_img = item
                    ntxt = _ocr_pil_to_text(pil_img, psm=6)
                    nst, nbas = detect_statement_header(ntxt)
                    nl = ntxt.lower()
                    if nst:
                        # Inherit parent_bas ONLY from an Auditor's Report (parent_st is None) — never overwrite a brand-new standalone primary statement header!
                        if parent_st is None and nbas == "UNCONSOLIDATED" and "unconsolidated" not in nl and "consolidated" not in nl:
                            nbas = parent_bas
                        return nbr_i, nh_tag, nst, nbas
                    if parent_st == "BS" and any(
                        k in nl
                        for k in (
                            "assets", "non-current assets", "non current assets", "current assets",
                            "equity and liabilities", "equity & liabilities", "non-current liabilities",
                            "current liabilities", "share capital", "total equity",
                        )
                    ):
                        if not any(ex in nl for ex in ("statement of profit", "statement of cash", "statement of changes in equity", "notes to")):
                            return nbr_i, nh_tag, "BS", parent_bas
                    if parent_st == "CF" and any(k in nl for k in ("financing activities", "investing activities", "cash flows from")):
                        return nbr_i, nh_tag, "CF", parent_bas
                    return nbr_i, nh_tag, None, parent_bas

                with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                    for nbr_i, nh_tag, nst, nbas in pool.map(_scan_nbr, nbr_jobs):
                        if nst:
                            candidate_views[(nbr_i, nh_tag)] = (nst, nbas)

        # Render full 300-DPI cropped half-or-full images on main thread, then extract word coords in parallel
        full_jobs: List[Tuple[int, str, str, str, Image.Image]] = []
        for idx, half_tag in sorted(candidate_views.keys()):
            stmt_type, basis = candidate_views[(idx, half_tag)]
            page = doc[idx]
            vmap = dict(_page_view_clips(page))
            vrect = vmap.get(half_tag, page.rect)
            pix = page.get_pixmap(dpi=300, clip=vrect)
            full_jobs.append((idx, half_tag, stmt_type, basis, _pixmap_to_gray_pil(pix)))

        ocr_pages_payload: List[Dict[str, Any]] = []
        if full_jobs:
            def _extract_full(item: Tuple[int, str, str, str, Image.Image]) -> Dict[str, Any]:
                pg_idx, h_tag, st_type, bas, pil_img = item
                full_txt, word_rows = _ocr_pil_to_word_rows(pil_img, dpi=300, psm=6)
                return {
                    "page_number": pg_idx + 1,
                    "half": h_tag,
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
        has_explicit_fn_ped = bool(extract_period_end_from_filename(self.filename)) if self.is_interim else False
        # Group contiguous pages into clusters per (basis, stmt_type) — prevents mixing unrelated sections
        clusters: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        doc_detected_ped: Optional[str] = None
        for p in cached.get("ocr_pages", []):
            key = (p["basis"], p["stmt_type"])
            raw_rows = p.get("rows")
            if raw_rows:
                rows = [[(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])) for w in r] for r in raw_rows]
            else:
                rows = _ocr_text_to_synthetic_rows(p["text"])
            pg_parsed = parse_period_end(p.get("text", ""), self.fye_month_hint, is_interim=self.is_interim)
            pg_ped = pg_parsed[1] if pg_parsed else None
            if pg_ped and doc_detected_ped is None:
                if not self.is_interim or int(pg_ped[5:7]) != (self.fye_month_hint or 6):
                    doc_detected_ped = pg_ped
            pg_num = int(p["page_number"])
            clist = clusters.setdefault(key, [])
            if clist and (pg_num - clist[-1]["pages"][-1][0] <= 2) and len(clist[-1]["pages"]) < 4:
                clist[-1]["pages"].append((pg_num, rows))
                if not clist[-1].get("ped") and pg_ped:
                    clist[-1]["ped"] = pg_ped
            else:
                clist.append({"scale": p.get("scale", 1000.0), "pages": [(pg_num, rows)], "ped": pg_ped})

        results: List[ExtractedStatement] = []
        for (basis, stmt_type), clist in clusters.items():
            for info in clist:
                use_ped = period_end_date
                if not has_explicit_fn_ped:
                    cand_ped = info.get("ped") or doc_detected_ped
                    if cand_ped and (not self.is_interim or int(cand_ped[5:7]) != (self.fye_month_hint or 6)):
                        use_ped = cand_ped
                use_fy = int(use_ped[:4]) if re.match(r"^20\d{2}-", use_ped or "") else fiscal_year
                stmts = extract_statement_pages_from_rows(
                    pages_rows=info["pages"],
                    stmt_type=stmt_type,
                    basis=basis,
                    default_current_yr=use_fy,
                    period_end_date=use_ped,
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
