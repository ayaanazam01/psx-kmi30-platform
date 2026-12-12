import { useState } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { AppLayout } from './components/ui';
import {
  ConstituentExplorerPage,
  MarketOverviewPage,
  UndervaluationScreenerPage,
} from './pages/MarketPages';
import {
  CompanyOverviewPage,
  FinancialStatementsPage,
  ForensicQualityPage,
  RatioAnalysisPage,
} from './pages/CompanyPages';
import {
  PeerComparisonPage,
  SectorIntelligencePage,
  ValuationModelsPage,
} from './pages/ValuationSectorPages';
import {
  DataQualityPage,
  MethodologyPage,
  MLResearchPage,
  ResearchReportPage,
} from './pages/ResearchSystemPages';

export default function App() {
  const [selectedTicker, setSelectedTicker] = useState<string>('LUCK');

  return (
    <AppLayout selectedTicker={selectedTicker} onSelectTicker={setSelectedTicker}>
      <Routes>
        <Route path="/" element={<MarketOverviewPage onSelectTicker={setSelectedTicker} />} />
        <Route path="/universe" element={<ConstituentExplorerPage onSelectTicker={setSelectedTicker} />} />
        <Route path="/company/:ticker" element={<CompanyOverviewPage selectedTicker={selectedTicker} />} />
        <Route path="/financials/:ticker" element={<FinancialStatementsPage selectedTicker={selectedTicker} />} />
        <Route path="/ratios/:ticker" element={<RatioAnalysisPage selectedTicker={selectedTicker} />} />
        <Route path="/forensics/:ticker" element={<ForensicQualityPage selectedTicker={selectedTicker} />} />
        <Route path="/valuation/:ticker" element={<ValuationModelsPage selectedTicker={selectedTicker} />} />
        <Route path="/compare" element={<PeerComparisonPage />} />
        <Route path="/sectors" element={<SectorIntelligencePage />} />
        <Route path="/screener" element={<UndervaluationScreenerPage onSelectTicker={setSelectedTicker} />} />
        <Route path="/ml-lab" element={<MLResearchPage />} />
        <Route path="/reports/:ticker" element={<ResearchReportPage selectedTicker={selectedTicker} />} />
        <Route path="/data-quality" element={<DataQualityPage />} />
        <Route path="/methodology" element={<MethodologyPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppLayout>
  );
}
