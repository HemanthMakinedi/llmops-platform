import React, { useState } from "react";
import { Layout, type NavPage } from "./components/Layout";
import { CostAnalyticsPage } from "./pages/CostAnalyticsPage";
import { MonitoringPage } from "./pages/MonitoringPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PlaygroundPage } from "./pages/PlaygroundPage";
import { RequestLogsPage } from "./pages/RequestLogsPage";

export const App: React.FC = () => {
  const [activePage, setActivePage] = useState<NavPage>("overview");

  return (
    <Layout activePage={activePage} onNavigate={setActivePage}>
      {activePage === "overview" && <OverviewPage />}
      {activePage === "playground" && <PlaygroundPage />}
      {activePage === "logs" && <RequestLogsPage />}
      {activePage === "monitoring" && <MonitoringPage />}
      {activePage === "cost" && <CostAnalyticsPage />}
    </Layout>
  );
};

export default App;
