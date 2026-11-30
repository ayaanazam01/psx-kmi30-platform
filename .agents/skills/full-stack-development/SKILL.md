---
name: full-stack-development
description: >-
  Use this skill for designing, developing, and optimizing the web application interface,
  React + Vite + TypeScript frontend, Tailwind CSS styling, financial charting (Recharts,
  Lightweight Charts), interactive DCF sensitivity tables, data provenance viewers, and
  seamless FastAPI REST backend integration for the PSX KMI-30 platform.
---

# Full-Stack Development Skill

This skill governs the frontend web application architecture, user experience design, interactive financial visualizations, and end-to-end API integration for the PSX KMI-30 research platform.

It is dedicated to presenting complex financial statement data, quantitative factor models, Shariah compliance scorecards, and interactive valuation engines through an institutional-grade, high-density, accessible web interface.

---

## 1. Activation Criteria

### When to Activate
Activate this skill whenever the task involves:
- Developing or modifying React + Vite + TypeScript user interface components and layouts.
- Styling components using Tailwind CSS, Shadcn UI patterns, or Radix UI primitives.
- Implementing financial data visualizations: historical revenue/margin charts, radar charts for multi-factor scores, candlestick price charts, and DCF sensitivity matrices.
- Building interactive financial tools: real-time DCF valuation sliders, scenario toggles (Bear/Base/Bull), and circular debt haircut controls.
- Designing and implementing the **Data Provenance Viewer** (displaying source PDF names, SHA-256 hashes, page references, and extraction coordinates for any clicked metric).
- Integrating frontend data fetching with backend FastAPI endpoints using TanStack Query (React Query) and Axios/Fetch.
- Designing print/PDF export layouts for institutional equity research briefs.

### When NOT to Activate
- Do NOT activate for PDF OCR processing, table parsing, or chart-of-accounts mapping $\rightarrow$ Activate `financial-data-engineering`.
- Do NOT activate for mathematical formulation of WACC, CAPM, or valuation equations $\rightarrow$ Activate `quantitative-finance`.
- Do NOT activate for database schema migrations, SQL query design, or backend pipeline jobs $\rightarrow$ Activate `python-data-engineering`.
- Do NOT activate for machine learning model training, cross-validation, or hyperparameter tuning $\rightarrow$ Activate `machine-learning-research`.
- Do NOT activate for qualitative investment thesis research or macro analysis $\rightarrow$ Activate `psx-kmi30-equity-research`.
- Do NOT activate for writing automated test suites, end-to-end Cypress/Playwright scripts $\rightarrow$ Activate `software-testing-qa`.

---

## 2. Technology Stack & Component Architecture

```
frontend/
├── src/
│   ├── assets/              # Static icons, logos
│   ├── components/
│   │   ├── common/          # Button, Modal, Card, Badge, Skeleton, Table
│   │   ├── valuation/       # DcfSlider, SensitivityMatrix, ScenarioComparison
│   │   ├── financials/      # StatementViewer, LineItemDrilldown, ProvenanceDrawer
│   │   ├── shariah/         # ShariahScorecard, PurificationCalculator
│   │   ├── factors/         # FactorRadarChart, ScreenerTable, QuantDistribution
│   │   └── research/        # ThesisViewer, PreMortemCard, ReportExporter
│   ├── hooks/               # useCompanies, useFinancials, useValuation, useProvenance
│   ├── services/            # Typed API client functions (Axios/Fetch)
│   ├── types/               # TypeScript interfaces matching backend Pydantic schemas
│   ├── pages/               # DashboardPage, CompanyDetailPage, ScreenerPage, ResearchPage
│   ├── App.tsx
│   └── main.tsx
├── tailwind.config.js
├── vite.config.ts
└── tsconfig.json
```

---

## 3. Financial UI/UX Design Principles

1. **High Data Density & Tabular Alignment**: Financial professionals require compact, readable data tables. Always use monospaced, tabular numbers (`font-mono tabular-nums`) for currency amounts, ratios, and percentages to ensure vertical column alignment.
2. **Visual Distinction of Fact vs. Model Estimate**:
   - **Audited Primary Facts**: Render with a solid green status badge (e.g., `<Badge variant="verified">Audited Annual Report</Badge>`).
   - **Modeled Estimates / Assumptions**: Render with an amber or blue badge (e.g., `<Badge variant="modeled">DCF Projected</Badge>`), signaling to the user that assumptions are active.
3. **Audit Provenance Modal / Drawer**: Clicking on any reported financial metric (e.g., Revenue of PKR 45.2B) must trigger the Provenance Drawer, displaying:
   - Source PDF file name and publication date.
   - Cryptographic SHA-256 hash.
   - Exact page number and note disclosure reference.
   - Verification status: Verified vs. Flagged.
4. **Resilient Loading & Empty States**:
   - Never show a blank white screen during API latency. Use skeleton loaders that mimic the table/chart geometry.
   - If a company lacks primary data for a given year, show an explicit banner: *"Primary source report missing for FY2021. Data not interpolated."*

---

## 4. Key Interactive Financial Components

### A. Real-Time DCF Sensitivity Matrix Component
The user can adjust WACC ($18.0\% \text{ to } 26.0\%$) and Terminal Growth ($1.5\% \text{ to } 3.5\%$) via sliders, updating a $5 \times 5$ sensitivity table:

```tsx
interface SensitivityMatrixProps {
  baseWacc: number;
  baseGrowth: number;
  matrixData: {
    wacc: number;
    growthRates: { growth: number; intrinsicValue: number; upsideDownside: number }[];
  }[];
  currentPrice: number;
}

export const SensitivityMatrix: React.FC<SensitivityMatrixProps> = ({
  baseWacc,
  baseGrowth,
  matrixData,
  currentPrice
}) => {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-700 bg-slate-900 p-4">
      <h4 className="text-sm font-semibold text-slate-200 mb-2">
        Intrinsic Value Sensitivity (WACC vs. Terminal Growth)
      </h4>
      <table className="min-w-full text-xs font-mono tabular-nums">
        <thead>
          <tr className="border-b border-slate-800">
            <th className="p-2 text-left text-slate-400">WACC \ Growth</th>
            {matrixData[0].growthRates.map((g) => (
              <th key={g.growth} className="p-2 text-right text-slate-400">
                {(g.growth * 100).toFixed(1)}%
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {matrixData.map((row) => (
            <tr key={row.wacc} className="border-b border-slate-800/50 hover:bg-slate-800/40">
              <td className="p-2 font-medium text-slate-300">{(row.wacc * 100).toFixed(1)}%</td>
              {row.growthRates.map((cell) => {
                const isUndervalued = cell.intrinsicValue > currentPrice;
                return (
                  <td
                    key={cell.growth}
                    className={`p-2 text-right font-medium ${
                      isUndervalued ? 'text-emerald-400 bg-emerald-950/20' : 'text-rose-400 bg-rose-950/20'
                    }`}
                  >
                    PKR {cell.intrinsicValue.toFixed(1)}
                    <span className="block text-[10px] text-slate-500">
                      {cell.upsideDownside > 0 ? '+' : ''}
                      {(cell.upsideDownside * 100).toFixed(1)}%
                    </span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
```

### B. Shariah Screening Scorecard Component
Displays the 6 KMI-30 criteria with color-coded pass/fail indicators, threshold markers, and the dividend purification requirement:

```tsx
interface ShariahScreeningProps {
  ticker: string;
  isCompliant: boolean;
  debtToAssets: number; // Threshold < 0.37
  nonCompliantInvestments: number; // Threshold < 0.33
  nonCompliantIncome: number; // Threshold < 0.05
  illiquidToAssets: number; // Threshold > 0.25
  purificationRatio: number;
}

export const ShariahScorecard: React.FC<ShariahScreeningProps> = ({
  ticker,
  isCompliant,
  debtToAssets,
  nonCompliantInvestments,
  nonCompliantIncome,
  illiquidToAssets,
  purificationRatio,
}) => {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-5 shadow-lg">
      <div className="flex items-center justify-between border-b border-slate-800 pb-3">
        <h3 className="text-base font-semibold text-slate-100">KMI-30 Shariah Scorecard: {ticker}</h3>
        <span
          className={`px-3 py-1 text-xs font-semibold rounded-full ${
            isCompliant ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30' : 'bg-rose-500/20 text-rose-400 border border-rose-500/30'
          }`}
        >
          {isCompliant ? 'Shariah Compliant' : 'Non-Compliant'}
        </span>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-4 text-xs">
        <div className="p-3 rounded-lg bg-slate-800/40">
          <div className="text-slate-400">Debt / Total Assets</div>
          <div className={`text-sm font-mono mt-1 ${debtToAssets < 0.37 ? 'text-emerald-400' : 'text-rose-400'}`}>
            {(debtToAssets * 100).toFixed(2)}% <span className="text-[10px] text-slate-500">(&lt; 37.0%)</span>
          </div>
        </div>
        <div className="p-3 rounded-lg bg-slate-800/40">
          <div className="text-slate-400">Non-Compliant Investments</div>
          <div className={`text-sm font-mono mt-1 ${nonCompliantInvestments < 0.33 ? 'text-emerald-400' : 'text-rose-400'}`}>
            {(nonCompliantInvestments * 100).toFixed(2)}% <span className="text-[10px] text-slate-500">(&lt; 33.0%)</span>
          </div>
        </div>
        <div className="p-3 rounded-lg bg-slate-800/40">
          <div className="text-slate-400">Non-Compliant Income</div>
          <div className={`text-sm font-mono mt-1 ${nonCompliantIncome < 0.05 ? 'text-emerald-400' : 'text-rose-400'}`}>
            {(nonCompliantIncome * 100).toFixed(2)}% <span className="text-[10px] text-slate-500">(&lt; 5.0%)</span>
          </div>
        </div>
        <div className="p-3 rounded-lg bg-slate-800/40">
          <div className="text-slate-400">Illiquid / Total Assets</div>
          <div className={`text-sm font-mono mt-1 ${illiquidToAssets > 0.25 ? 'text-emerald-400' : 'text-rose-400'}`}>
            {(illiquidToAssets * 100).toFixed(2)}% <span className="text-[10px] text-slate-500">(&gt; 25.0%)</span>
          </div>
        </div>
      </div>
      {purificationRatio > 0 && (
        <div className="mt-3 text-xs text-amber-300/90 bg-amber-950/20 border border-amber-800/40 rounded p-2">
          Dividend Purification Required: <strong>{(purificationRatio * 100).toFixed(2)}%</strong> of gross dividend income.
        </div>
      )}
    </div>
  );
};
```

---

## 5. API Data Integration Standards

1. **Strict TypeScript Typing**: Generate or mirror TypeScript interfaces directly from backend Pydantic models. Never use `any`.
2. **TanStack Query Configuration**: Configure aggressive stale-while-revalidate policies with explicit caching:
   ```typescript
   export const useCompanyFinancials = (ticker: string) => {
     return useQuery({
       queryKey: ['financials', ticker],
       queryFn: () => api.get(`/api/v1/companies/${ticker}/financials`).then((res) => res.data),
       staleTime: 1000 * 60 * 30, // 30 minutes
       retry: 1,
     });
   };
   ```

---

## 6. Validation Checklist

Before submitting full-stack development tasks:
- [ ] TypeScript compiles cleanly with `strict: true` and zero `any` types.
- [ ] All monetary values and ratios use tabular, monospaced numerals (`tabular-nums font-mono`).
- [ ] Primary audited facts are visually differentiated from modeled/projected figures.
- [ ] Provenance modal displays source PDF name, SHA-256 hash, and page numbers.
- [ ] Interactive valuation controls (DCF sliders, sensitivity matrix) update responsively without lag.
- [ ] Responsive design verified for standard desktop displays ($1920\times 1080$, $1440\times 900$) and laptops.
- [ ] Zero legacy code, stale templates, or external Devin assets incorporated.

