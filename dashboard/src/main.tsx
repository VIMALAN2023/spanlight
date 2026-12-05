import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AgentsPage } from "./pages/Agents";
import { ModelsPage } from "./pages/Models";
import { OverviewPage } from "./pages/Overview";
import { QualityPage } from "./pages/Quality";
import { SystemPage } from "./pages/System";
import { TraceDetailPage } from "./pages/TraceDetail";
import { TracesPage } from "./pages/Traces";
import { FiltersProvider } from "./state";
import "./styles.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <FiltersProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<OverviewPage />} />
            <Route path="traces" element={<TracesPage />} />
            <Route path="traces/:traceId" element={<TraceDetailPage />} />
            <Route path="agents" element={<AgentsPage />} />
            <Route path="models" element={<ModelsPage />} />
            <Route path="quality" element={<QualityPage />} />
            <Route path="system" element={<SystemPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </FiltersProvider>
  </React.StrictMode>,
);
