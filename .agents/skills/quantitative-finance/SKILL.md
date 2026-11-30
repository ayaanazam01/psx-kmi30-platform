---
name: quantitative-finance
description: >-
  Use this skill for mathematical and statistical financial modeling, including cost of capital
  (WACC/CAPM adjusted for Pakistan sovereign risk), sector-appropriate valuation engines
  (DCF, DDM, SOTP, multiples), forensic earnings quality metrics (Beneish M-Score, Altman Z-Score,
  Sloan Accruals, Piotroski F-Score), multi-factor scoring systems, and point-in-time quantitative
  backtesting on PSX KMI-30 equities.
---

# Quantitative Finance Skill

This skill defines the mathematical, statistical, and algorithmic finance standards for valuing equities, scoring fundamental quality, assessing forensic accounting risk, and constructing multi-factor ranking engines for Pakistan Stock Exchange (PSX) securities.

Mathematical rigor, reproducible quantitative formulations, strict point-in-time data awareness, and emerging-market risk calibration are the foundations of this skill.

---

## 1. Activation Criteria

### When to Activate
Activate this skill whenever the task involves:
- Calculating Cost of Equity ($K_e$), Cost of Debt ($K_d$), and Weighted Average Cost of Capital ($\text{WACC}$) adapted for Pakistan's sovereign risk and interest rate regimes.
- Building, calibrating, or running intrinsic valuation models: Discounted Cash Flow ($\text{DCF}$), Dividend Discount Model ($\text{DDM}$), Free Cash Flow to Firm ($\text{FCFF}$), Free Cash Flow to Equity ($\text{FCFE}$), Residual Income Model ($\text{RIM}$), and Sum-of-the-Parts ($\text{SOTP}$).
- Performing statistical relative valuation: peer percentiles, sector distributions, enterprise value adjustments, and multiple compression/expansion dynamics.
- Implementing forensic accounting and earnings quality algorithms: Beneish M-Score, Altman Z'-Score for emerging markets, Sloan Accrual Ratio, and Piotroski F-Score.
- Designing multi-factor quantitative ranking frameworks: Value, Quality, Momentum, and Low Volatility factors with winsorization and sector neutralization.
- Designing backtesting pipelines with strict prevention of lookahead bias, survivorship bias, and publication-lag violations.

### When NOT to Activate
- Do NOT activate for raw document PDF ingestion, OCR, or financial statement table extraction $\rightarrow$ Activate `financial-data-engineering`.
- Do NOT activate for database table schemas, database migrations, or FastAPI REST endpoints $\rightarrow$ Activate `python-data-engineering`.
- Do NOT activate for training black-box machine learning models or neural networks $\rightarrow$ Activate `machine-learning-research`.
- Do NOT activate for qualitative business moat narratives or subjective management assessment $\rightarrow$ Activate `psx-kmi30-equity-research`.
- Do NOT activate for frontend dashboards, user interfaces, or client-side charts $\rightarrow$ Activate `full-stack-development`.
- Do NOT activate for writing automated software test suites $\rightarrow$ Activate `software-testing-qa`.

---

## 2. Cost of Capital in Pakistan ($K_e$ & $\text{WACC}$)

Standard Western textbook CAPM parameters fail in Pakistan due to double-digit inflation, sovereign debt dynamics, and frequent currency adjustments. Analysts must use the **Emerging Market Adjusted CAPM**:

### Cost of Equity Formulation
$$K_e = R_f + \beta_{\text{adj}} \times \text{ERP} + \text{CRP}$$

Where:
1. **Risk-Free Rate ($R_f$)**: The 10-year Pakistan Investment Bond (PIB) yield or the 1-year Treasury Bill yield (SBP benchmark), depending on investment horizon. Never use US Treasury rates without explicit currency parity adjustment.
2. **Adjusted Beta ($\beta_{\text{adj}}$)**: Regress 3-to-5-year weekly returns against the KMI-30 / KSE-100 index, then apply Blume adjustment to pull toward the mean:
   $$\beta_{\text{adj}} = 0.67 \times \beta_{\text{raw}} + 0.33 \times 1.0$$
3. **Equity Risk Premium ($\text{ERP}$)**: Historical excess return of Pakistan equities over sovereign paper (typically $5.5\% \text{--} 7.5\%$).
4. **Country Risk Premium / Sovereign Spread ($\text{CRP}$)**: Pakistan's sovereign credit default swap (CDS) spread or sovereign Eurobond spread over US Treasuries, ensuring country-specific default/macro risks are factored into the discount hurdle.

### Weighted Average Cost of Capital ($\text{WACC}$)
$$\text{WACC} = \left(\frac{E}{V} \times K_e\right) + \left(\frac{D}{V} \times K_d \times (1 - t)\right)$$

- $D$ is interest-bearing debt (conventional debt + Islamic financing obligations).
- $E$ is market capitalization (or target capital structure weight).
- $K_d$ is the effective borrowing rate (calculated from debt notes or benchmarked to $\text{KIBOR} + \text{spread}$).
- $t$ is the effective corporate tax rate (incorporating Super Tax enacted under Finance Acts).

> [!WARNING]
> **Sector Invariant**: Never apply $\text{WACC}$ or $\text{FCFF}$ to Financial Institutions or Islamic Banks (e.g., MEBL). Operating debt is their raw material. Use Dividend Discount Models ($\text{DDM}$) or Residual Income Models ($\text{RIM}$) based on Cost of Equity ($K_e$) and Tier-1 regulatory capital requirements.

---

## 3. Sector-Aware Valuation Framework

| Sector / Business Type | Primary Valuation Model | Secondary Model | Key Model Drivers & Safeguards |
| :--- | :--- | :--- | :--- |
| **Manufacturing & Cyclicals** (Cement, Steel, Autos) | Multi-Stage FCFF / DCF | EV/EBITDA, Normalized P/E across cycle | Cycle-normalized margins; capex vs depreciation parity; coal/energy price sensitivities. |
| **Fertilizer & Chemicals** | 2-Stage DDM / FCFF | SOTP, EV/EBITDA | Gas price disparity sensitivity; government subsidy collection discount; high dividend payout. |
| **Oil & Gas E&P** | Net Asset Value (NAV) / Reserve DCF | P/E, EV/BOE (Barrel of Oil Equiv.) | 15–30% haircut on circular debt receivables from gas utilities; reserve depletion schedules; Brent oil pricing. |
| **Power Generation (IPPs)** | Contractual DDM | DCF of Capacity Purchase Price | Cash flow discounting conditioned on government circular debt clearance tranches; dollar indexation. |
| **Technology** | 3-Stage FCFF | PEG, EV/Sales, EV/EBITDA | High growth fade rate; dollar-denominated revenue margins; talent retention cost escalation. |
| **Islamic Commercial Banks** | Excess Return / DDM | Price to Tangible Book (P/TBV) | Return on Equity ($\text{ROE}$) vs $K_e$; SBP minimum Capital Adequacy Ratio ($\text{CAR}$) constraints. |

### Terminal Value Discipline
Terminal value ($TV$) accounts for $60\text{--}80\%$ of DCF value and is prone to distortion. Enforce these constraints:
1. **Terminal Growth Rate ($g$) Constraint**:
   $$g \le \min(\text{Long-Term Sustainable Real GDP Growth of Pakistan}, 3.5\%)$$
   *(Never set $g > 4.5\%$, as that implies the company will outgrow the entire national economy in perpetuity).*
2. **Implied Exit Multiple Check**: Always compute the exit multiple implied by the terminal value:
   $$\text{Implied Exit EV/EBITDA} = \frac{TV_N}{\text{EBITDA}_N}$$
   If the implied multiple exceeds the sector's historical peak, the terminal growth or terminal margin assumption must be revised downward.

---

## 4. Forensic Accounting & Earnings Quality Algorithms

Every company's historical financial statements must be programmatically processed through forensic diagnostics:

### A. Beneish M-Score (Earnings Manipulation Detection)
$$M = -4.84 + 0.920 \cdot \text{DSRI} + 0.528 \cdot \text{GMI} + 0.404 \cdot \text{AQI} + 0.892 \cdot \text{SGI} + 0.115 \cdot \text{DEPI} - 0.172 \cdot \text{SGAI} + 4.037 \cdot \text{TATA} + 0.0327 \cdot \text{LVGI}$$

Where:
- $\text{DSRI}$: Days Sales in Receivables Index: $\frac{\text{Receivables}_t / \text{Sales}_t}{\text{Receivables}_{t-1} / \text{Sales}_{t-1}}$.
- $\text{GMI}$: Gross Margin Index: $\frac{\text{Gross Margin}_{t-1}}{\text{Gross Margin}_t}$.
- $\text{AQI}$: Asset Quality Index: $\frac{1 - (\text{Current Assets}_t + \text{PPE}_t + \text{Securities}_t) / \text{Total Assets}_t}{1 - (\text{Current Assets}_{t-1} + \text{PPE}_{t-1} + \text{Securities}_{t-1}) / \text{Total Assets}_{t-1}}$.
- $\text{SGI}$: Sales Growth Index: $\frac{\text{Sales}_t}{\text{Sales}_{t-1}}$.
- $\text{DEPI}$: Depreciation Index: $\frac{\text{Depr Rate}_{t-1}}{\text{Depr Rate}_t}$.
- $\text{SGAI}$: Sales, General & Administrative Expense Index.
- $\text{TATA}$: Total Accruals to Total Assets: $\frac{\text{Operating Income}_t - \text{CFO}_t}{\text{Total Assets}_t}$.
- $\text{LVGI}$: Leverage Index: $\frac{\text{Total Long-Term Debt}_t / \text{Total Assets}_t}{\text{Total Long-Term Debt}_{t-1} / \text{Total Assets}_{t-1}}$.

**Decision Rule**:
- $M\text{-Score} > -1.78$: High probability of earnings manipulation.
- $M\text{-Score} \le -1.78$: Low probability of earnings manipulation.

### B. Altman Z'-Score for Emerging Markets & Non-Manufacturing
$$Z' = 0.717 X_1 + 0.847 X_2 + 3.107 X_3 + 0.420 X_4 + 0.998 X_5$$
- $X_1 = \frac{\text{Working Capital}}{\text{Total Assets}}$
- $X_2 = \frac{\text{Retained Earnings}}{\text{Total Assets}}$
- $X_3 = \frac{\text{EBIT}}{\text{Total Assets}}$
- $X_4 = \frac{\text{Book Value of Equity}}{\text{Total Liabilities}}$
- $X_5 = \frac{\text{Sales}}{\text{Total Assets}}$

**Thresholds**:
- $Z' > 2.90$: Safe Zone.
- $1.23 \le Z' \le 2.90$: Grey Zone.
- $Z' < 1.23$: Distress Zone.

### C. Sloan Accrual Ratio
$$\text{Accrual Ratio} = \frac{\text{Net Income} - (\text{CFO} + \text{CFI})}{\text{Average Total Assets}}$$
A ratio $> +10\%$ indicates low-quality earnings driven by non-cash accruals; a ratio $< -10\%$ indicates conservative accounting or aggressive write-downs.

---

## 5. Multi-Factor Scoring & Ranking Architecture

```
[Normalized Financials & Market Data]
                 │
                 ▼
     [Factor Computation Engine]
     ├── Value: Earnings Yield, FCF Yield, Book/Price
     ├── Quality: ROIC, Gross Profitability, Low Accruals
     ├── Momentum: 6M / 12M Return (excluding 1M)
     └── Low Volatility: Downside Semi-Variance, Beta
                 │
                 ▼
   [Statistical Outlier Winsorization]
                 │
                 ▼
     [Sector-Neutral Z-Scoring]
                 │
                 ▼
[Weighted Composite Rank: 0 to 100 Percentile]
```

### Statistical Pipeline Steps
1. **Outlier Winsorization**: Cap extreme raw metrics at the 1st and 99th percentiles:
   $$X_{\text{winsorized}} = \min(\max(X, P_1), P_{99})$$
2. **Sector-Neutral Standardization**: Standardize within sector clusters to prevent structural sector bias (e.g., Tech consistently scoring higher P/B than Cement):
   $$Z_{i, s} = \frac{X_{i, s} - \mu_s}{\sigma_s}$$
3. **Directional Inversion**: For inverse metrics (e.g., Debt/Equity, Accruals, Volatility, P/E), invert the sign so higher always equals better:
   $$Z_{\text{standardized}} = -Z_{\text{raw}}$$
4. **Composite Factor Score**:
   $$\text{Composite Score}_i = w_v Z_{\text{Value}} + w_q Z_{\text{Quality}} + w_m Z_{\text{Momentum}} + w_{lv} Z_{\text{LowVol}}$$
   *(Default institutional weights: Value $30\%$, Quality $35\%$, Momentum $20\%$, Low Volatility $15\%$).*

---

## 6. Point-in-Time Data Governance (Anti-Lookahead)

1. **Publication Lag Rule**: PSX listed companies have up to 120 days post fiscal year-end to file audited annual accounts. The factor model must not make FY24 data available to the ranking engine on June 30, 2024. The availability timestamp must reflect the actual PUCAR/PSX announcement date (typically October or November).
2. **Constituent Point-in-Time Universe**: KMI-30 undergoes semi-annual rebalancing (effective in June and December). Quantitative backtests must use the constituents active on each specific historical rebalance date to eliminate survivorship bias.
3. **Transaction Costs & Illiquidity**: PSX trading incurs broker commissions, CDC charges, SECP transaction fees, and Capital Gains Tax (CGT). Any backtested quantitative strategy must incorporate a realistic round-trip friction cost of at least $35\text{--}50\text{ bps}$.

---

## 7. Validation Checklist

Before releasing any quantitative model output:
- [ ] Risk-free rate and ERP reflect current Pakistan macroeconomic and sovereign debt conditions.
- [ ] Appropriate sector model is selected (no DCF on banks; no unhaircut receivables on E&P/Power).
- [ ] Terminal growth rate does not exceed $3.5\%$ and implied exit multiple is verified.
- [ ] Forensic scores (Beneish M-Score, Altman Z', Sloan Accruals, Piotroski F-Score) are computed.
- [ ] Factor scores are winsorized and sector-neutralized.
- [ ] Historical data simulates true point-in-time publication dates with zero lookahead bias.
- [ ] Survivorship bias is prevented by referencing historical constituent rebalancing lists.

