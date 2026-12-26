import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { AgentsPage } from "./pages/AgentsPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ExecutePage } from "./pages/ExecutePage";
import { HistoryPage } from "./pages/HistoryPage";
import { ReportPage } from "./pages/ReportPage";
import { ReportsPage } from "./pages/ReportsPage";
import { RunPage } from "./pages/RunPage";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <header className="topbar">
        <NavLink to="/" className="brand"><b>SUYANGJE</b><span>수양제 보안 검증 관제</span></NavLink>
        <nav aria-label="주 메뉴"><NavLink to="/" end>관제 현황</NavLink><NavLink to="/execute">검증 실행</NavLink><NavLink to="/history">검증 이력</NavLink><NavLink to="/reports">통합 보고서</NavLink></nav>
        <span className="scope">로컬 랩 전용 v0.1.1</span>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/execute" element={<ExecutePage />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/runs/:runId" element={<RunPage />} />
          <Route path="/runs/:runId/agents" element={<AgentsPage />} />
          <Route path="/runs/:runId/report" element={<ReportPage />} />
          <Route path="*" element={<p className="empty">없는 화면입니다.</p>} />
        </Routes>
      </main>
    </BrowserRouter>
  </StrictMode>,
);
