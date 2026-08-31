import { HashRouter, Routes, Route } from 'react-router-dom';
import { lazy, Suspense } from 'react';
import BottomNav from './components/BottomNav';
import LoadingSpinner from './components/LoadingSpinner';
import { COLORS } from './theme';

// Lazy-load all pages for code splitting
const DashboardPage = lazy(() => import('./pages/DashboardPage'));
const GraphsPage = lazy(() => import('./pages/GraphsPage'));
const EarlyWarningPage = lazy(() => import('./pages/EarlyWarningPage'));
const HistoryPage = lazy(() => import('./pages/HistoryPage'));
const AiPage = lazy(() => import('./pages/AiPage'));
const CardiovascularPage = lazy(() => import('./pages/CardiovascularPage'));
const RiskProfilePage = lazy(() => import('./pages/RiskProfilePage'));
const ProfileHistoryPage = lazy(() => import('./pages/ProfileHistoryPage'));
const FoodTrackingPage = lazy(() => import('./pages/FoodTrackingPage'));
const MedicineTrackingPage = lazy(() => import('./pages/MedicineTrackingPage'));
const SchedulePage = lazy(() => import('./pages/SchedulePage'));
const AcvpuPage = lazy(() => import('./pages/AcvpuPage'));
const TrendAnalysisPage = lazy(() => import('./pages/TrendAnalysisPage'));
const TelegramDevicesPage = lazy(() => import('./pages/TelegramDevicesPage'));
const RoutingPage = lazy(() => import('./pages/RoutingPage'));
const PatientRemindersPage = lazy(() => import('./pages/PatientRemindersPage'));

function PageFallback() {
  return <LoadingSpinner text="Loading page..." />;
}

export default function App() {
  return (
    <HashRouter>
      <div className="app-content">
        <Suspense fallback={<PageFallback />}>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/graphs" element={<GraphsPage />} />
            <Route path="/early-warning" element={<EarlyWarningPage />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/ai" element={<AiPage />} />
            <Route path="/cardiovascular" element={<CardiovascularPage />} />
            <Route path="/risk-profile" element={<RiskProfilePage />} />
            <Route path="/profile-history" element={<ProfileHistoryPage />} />
            <Route path="/food" element={<FoodTrackingPage />} />
            <Route path="/medicine" element={<MedicineTrackingPage />} />
            <Route path="/schedule" element={<SchedulePage />} />
            <Route path="/acvpu" element={<AcvpuPage />} />
            <Route path="/trend-analysis" element={<TrendAnalysisPage />} />
            <Route path="/devices" element={<TelegramDevicesPage />} />
            <Route path="/routing" element={<RoutingPage />} />
            <Route path="/reminders" element={<PatientRemindersPage />} />
          </Routes>
        </Suspense>
      </div>
      <BottomNav />
      {/* Desktop: show a subtle top bar instead of bottom nav */}
      <style>{`
        @media (min-width: 1024px) {
          .app-content {
            padding-top: 16px;
          }
        }
      `}</style>
    </HashRouter>
  );
}
