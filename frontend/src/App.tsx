import { useState } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import AppLayout from './components/AppLayout';
import MarketOverviewPage from './pages/MarketOverviewPage';
import ConstituentExplorerPage from './pages/ConstituentExplorerPage';
import CompanyOverviewPage from './pages/CompanyOverviewPage';
import FinancialStatementsPage from './pages/FinancialStatementsPage';
import RatioAnalysisPage from './pages/RatioAnalysisPage';
import ForensicQualityPage from './pages/ForensicQualityPage';
import ValuationModelsPage from './pages/ValuationModelsPage';
import PeerComparisonPage from './pages/PeerComparisonPage';
import SectorIntelligencePage from './pages/SectorIntelligencePage';
import UndervaluationScreenerPage from './pages/UndervaluationScreenerPage';
import MLResearchPage from './pages/MLResearchPage';
import ResearchReportPage from './pages/ResearchReportPage';
import DataQualityPage from './pages/DataQualityPage';
import MethodologyPage from './pages/MethodologyPage';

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
