# PSX KMI-30 Extraction Accuracy & Blind Golden Benchmark Report (Stage 2)

**Generated:** 2026-12-13 (UTC)  
**Database State:** `2,944` statements (`2,333 VERIFIED` = `981 FY` + `1,352 Q1/H1/9M`; `197 REVIEW_REQUIRED`; `414 REJECTED`), `39,083` line items, `0` Q4 misclassifications, `0` intra-filing scale clashes, `0` look-ahead violations.

---

## 1. Headline Blind-Test & Coverage Scoreboard

| Metric | Target | Measured Result | Status |
|---|---:|---:|---|
| **BLIND TEST Verbatim PDF Accuracy (`8` holdout companies across `7` sectors)** | `>= 99.50%` | **`97.401%`** (`937/962`) | **BELOW TARGET (see mismatches)** |
| **DEV SET Verbatim PDF Accuracy (`7` companies)** | `>= 99.50%` | **`97.190%`** (`761/783`) | **BELOW TARGET** |
| **30-Company × Latest-4-FY Required-Field Coverage** | `>= 95.00%` | **`89.81%`** (`1067/1188`) | **BELOW TARGET (shortfalls itemized)** |
| **Provenance Completeness (`source_doc_sha256`, `page_number`, `reporting_scale`, `publication_date`)** | `100.0%` | **`100.0%`** across all `2,333` VERIFIED statements | **PASS** |
| **Intra-Filing Scale Coherence (BS/PL/CF identical scale)** | `0` clashes | **`0` clashes** across `30/30` companies | **PASS** |

## 2. Blind-Test Breakdown by Sector & Document Type

| Sector | Exact Verbatim Matches | Checked | Accuracy |
|---|---:|---:|---:|
| `CEMENT` | 72 | 76 | **94.74%** |
| `E_AND_P` | 121 | 121 | **100.00%** |
| `FERTILIZER` | 19 | 21 | **90.48%** |
| `OMC` | 83 | 87 | **95.40%** |
| `PHARMA` | 208 | 215 | **96.74%** |
| `REFINERY` | 118 | 119 | **99.16%** |
| `TECH_AND_COMM` | 115 | 118 | **97.46%** |
| `TEXTILE_COMPOSITE` | 201 | 205 | **98.05%** |

| Document Type | Exact Verbatim Matches | Checked | Accuracy |
|---|---:|---:|---:|
| `ANNUAL` | 474 | 499 | **94.99%** |
| `INTERIM` | 463 | 463 | **100.00%** |

## 3. Required-Field Coverage by Canonical Concept (All 30 Companies × Latest 4 Verified FYs)

| Concept | Covered | Total | Coverage % |
|---|---:|---:|---:|
| `capex` | 72 | 116 | **62.1%** |
| `depreciation_amortisation` | 89 | 116 | **76.7%** |
| `gross_profit` | 106 | 116 | **91.4%** |
| `net_cash_cfo` | 107 | 120 | **89.2%** |
| `profit_after_tax` | 114 | 120 | **95.0%** |
| `profit_before_tax` | 114 | 120 | **95.0%** |
| `total_assets` | 117 | 120 | **97.5%** |
| `total_bank_income` | 4 | 4 | **100.0%** |
| `total_equity` | 117 | 120 | **97.5%** |
| `total_liabilities` | 117 | 120 | **97.5%** |
| `turnover_net` | 110 | 116 | **94.8%** |

## 4. Honest Disclosure of Shortfalls & Mismatches
- Total required-field shortfalls across all 30 companies × 4 FYs (`1188` cells): **`121`**.
  - `capex` (`44` missing): AIRLINK(FY2023), AIRLINK(FY2024), AIRLINK(FY2025), AIRLINK(FY2026), CPHL(FY2023), CPHL(FY2024), DGKC(FY2023), DGKC(FY2024), DGKC(FY2025), DGKC(FY2026)
  - `depreciation_amortisation` (`27` missing): EFERT(FY2021), EFERT(FY2022), ENGROH(FY2025), FFC(FY2024), FFL(FY2022), FFL(FY2023), FFL(FY2024), FFL(FY2025), GHNI(FY2023), GHNI(FY2024)
  - `net_cash_cfo` (`13` missing): EFERT(FY2021), EFERT(FY2022), ENGROH(FY2025), FFC(FY2024), FFL(FY2022), FFL(FY2023), FFL(FY2024), FFL(FY2025), MARI(FY2023), MARI(FY2026)
  - `gross_profit` (`10` missing): EFERT(FY2021), EFERT(FY2022), HCAR(FY2023), MARI(FY2023), MARI(FY2024), MARI(FY2025), MARI(FY2026), NRL(FY2023), NRL(FY2024), OGDC(FY2023)
  - `turnover_net` (`6` missing): EFERT(FY2021), EFERT(FY2022), HCAR(FY2023), NRL(FY2023), NRL(FY2024), OGDC(FY2023)
  - `profit_before_tax` (`6` missing): EFERT(FY2021), EFERT(FY2022), HCAR(FY2023), NRL(FY2023), NRL(FY2024), OGDC(FY2023)
  - `profit_after_tax` (`6` missing): EFERT(FY2021), EFERT(FY2022), HCAR(FY2023), NRL(FY2023), NRL(FY2024), OGDC(FY2023)
  - `total_assets` (`3` missing): AIRLINK(FY2023), MEBL(FY2022), TREET(FY2023)
  - `total_equity` (`3` missing): AIRLINK(FY2023), MEBL(FY2022), TREET(FY2023)
  - `total_liabilities` (`3` missing): AIRLINK(FY2023), MEBL(FY2022), TREET(FY2023)
- Blind-test verbatim check non-matches (`25` items):
  - `FCCL FY2023 FY UNCONSOLIDATED CF.depreciation_amortisation` = `3649886.0` (p.212, `FCCL_AnnualReport_FY2023.pdf` — `Depreciation + Depreciation on right of use asset + Amortization on intangibles (CFO Note)`)
  - `FCCL FY2024 FY UNCONSOLIDATED CF.depreciation_amortisation` = `4486442.0` (p.194, `FCCL_AnnualReport_FY2024.pdf` — `Depreciation on property, plant and equipment + Depreciation on right of use asset + Amortization on intangibles + Amortization of deferred grant (CFO Note)`)
  - `FCCL FY2025 FY UNCONSOLIDATED CF.depreciation_amortisation` = `5552784.0` (p.248, `FCCL_AnnualReport_FY2025.pdf` — `Depreciation on property, plant and equipment + Depreciation on right of use asset + Amortization on intangibles + Amortization of deferred grant (CFO Note)`)
  - `FCCL FY2026 FY UNCONSOLIDATED CF.depreciation_amortisation` = `5642589.0` (p.262, `FCCL_AnnualReport_FY2026.pdf` — `Depreciation on property, plant and equipment + Depreciation on right of use asset + Amortization on intangibles + Amortization of deferred grant (CFO Note)`)
  - `EFERT FY2024 FY CONSOLIDATED CF.depreciation_amortisation` = `4459183.0` (p.186, `EFERT_AnnualReport_FY2025.pdf` — `Depreciation (note 4.1) + Amortisation of intangibles (note 5.3) (CFO Note)`)
  - `EFERT FY2025 FY CONSOLIDATED CF.depreciation_amortisation` = `5255012.0` (p.186, `EFERT_AnnualReport_FY2025.pdf` — `Depreciation (note 4.1) + Amortisation of intangibles (note 5.3) (CFO Note)`)
  - `SNGP FY2022 FY UNCONSOLIDATED CF.depreciation_amortisation` = `19261782.0` (p.91, `SNGP_AnnualReport_FY2022.pdf` — `Depreciation on owned assets 20.1.3 + Depreciation on right of use assets + Amortization on intangible assets (CFO Note)`)
  - `SNGP FY2024 FY UNCONSOLIDATED CF.depreciation_amortisation` = `21055398.0` (p.180, `SNGP_AnnualReport_FY2025.pdf` — `Depreciation on operating fixed assets 19.1.3 + Depreciation on right-of-use assets + Amortization on intangible assets (CFO Note)`)
  - `SNGP FY2025 FY UNCONSOLIDATED CF.depreciation_amortisation` = `23126524.0` (p.186, `SNGP_AnnualReport_FY2025.pdf` — `Depreciation on operating fixed assets 18.1.3 + Depreciation on right-of-use assets + Amortization on intangible assets (CFO Note)`)
  - `SNGP FY2026 FY UNCONSOLIDATED CF.depreciation_amortisation` = `25446214.0` (p.214, `SNGP_AnnualReport_FY2026.pdf` — `Depreciation on operating fixed assets 18.1.3 + Depreciation on right-of-use assets + Amortization on intangible assets (CFO Note)`)
  - `ATRL FY2024 FY CONSOLIDATED CF.depreciation_amortisation` = `2788804.0` (p.258, `ATRL_AnnualReport_FY2024.pdf` — `Depreciation + Amortization of deferred grant (CFO Note)`)
  - `SEARL FY2023 FY CONSOLIDATED CF.depreciation_amortisation` = `765780.0` (p.237, `SEARL_AnnualReport_FY2023.pdf` — `Depreciation of property, plant and equipment + Depreciation of right-of-use assets + Depreciation of investment properties + Amortisation + Amortisation of transaction cost (CFO Note)`)
  - `SEARL FY2024 FY CONSOLIDATED CF.depreciation_amortisation` = `952718.0` (p.304, `SEARL_AnnualReport_FY2025.pdf` — `Depreciation of property, plant and equipment + Depreciation of right-of-use assets + Depreciation of investment properties + Amortisation + Amortisation of transaction cost (CFO Note)`)
  - `SEARL FY2024 FY UNCONSOLIDATED CF.depreciation_amortisation` = `595865.0` (p.168, `SEARL_AnnualReport_FY2025.pdf` — `Depreciation of property, plant and equipment + Depreciation of right-of-use assets + Depreciation of investment properties + Amortisation of intangible assets + Amortisation of transaction cost (CFO Note)`)
  - `SEARL FY2025 FY CONSOLIDATED CF.depreciation_amortisation` = `1006317.0` (p.304, `SEARL_AnnualReport_FY2025.pdf` — `Depreciation of property, plant and equipment + Depreciation of right-of-use assets + Depreciation of investment properties + Amortisation + Amortisation of transaction cost (CFO Note)`)
