import { useState, useEffect } from "react";
import { Routes, Route, NavLink } from "react-router-dom";
import { Moon, Sun } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { fetchApprovals } from "./api";
import Overview from "./pages/Overview";
import AuditLog from "./pages/AuditLog";
import AgentHealth from "./pages/AgentHealth";
import Approvals from "./pages/Approvals";
import DeptOverview from "./pages/DeptOverview";
import AgentDetail from "./pages/AgentDetail";
import PolicyObservatory from "./pages/PolicyObservatory";
import SetupWizard from "./pages/SetupWizard";
import TrustMap from "./pages/TrustMap";
import RuntimeRings from "./pages/RuntimeRings";
import SREConsole from "./pages/SREConsole";
import Compliance from "./pages/Compliance";

function PendingBadge() {
  const { data } = useQuery({
    queryKey: ["approvals-count"],
    queryFn: () => fetchApprovals({ status: "pending", page_size: 1 }),
    refetchInterval: 30_000,
  });
  const total: number = data?.total ?? 0;
  if (total === 0) return null;
  return (
    <span className="ml-1.5 inline-flex items-center justify-center min-w-[1rem] h-4 px-1 rounded-full bg-orange-400 text-white text-[10px] font-bold">
      {total > 99 ? "99+" : total}
    </span>
  );
}

export default function App() {
  const [dark, setDark] = useState(() => localStorage.getItem("theme") === "dark");

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("theme", dark ? "dark" : "light");
  }, [dark]);

  const navBase = "text-sm font-medium transition-colors";
  const active = "text-blue-600 dark:text-blue-400";
  const inactive = "text-gray-500 hover:text-gray-800 dark:text-gray-400 dark:hover:text-gray-200";

  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gray-900 text-gray-900 dark:text-white">
      <nav className="bg-white dark:bg-gray-800 border-b border-gray-200 dark:border-gray-700 px-6 py-3 flex items-center gap-6 shadow-sm">
        <span className="font-bold text-base tracking-tight mr-4">Kshetra</span>
        <NavLink to="/" end className={({ isActive }) => `${navBase} ${isActive ? active : inactive}`}>
          Overview
        </NavLink>
        <NavLink to="/audit" className={({ isActive }) => `${navBase} ${isActive ? active : inactive}`}>
          Audit Log
        </NavLink>
        <NavLink to="/observatory" className={({ isActive }) => `${navBase} ${isActive ? active : inactive}`}>
          Observatory
        </NavLink>
        <NavLink to="/agents" className={({ isActive }) => `${navBase} ${isActive ? active : inactive}`}>
          Agent Health
        </NavLink>
        <NavLink to="/approvals" className={({ isActive }) => `${navBase} ${isActive ? active : inactive} flex items-center`}>
          Approvals<PendingBadge />
        </NavLink>
        <NavLink to="/setup" className={({ isActive }) => `${navBase} ${isActive ? active : inactive}`}>
          Setup
        </NavLink>
        <NavLink to="/trust-map" className={({ isActive }) => `${navBase} ${isActive ? active : inactive}`}>
          Trust Map
        </NavLink>
        <NavLink to="/runtime" className={({ isActive }) => `${navBase} ${isActive ? active : inactive}`}>
          Runtime
        </NavLink>
        <NavLink to="/sre" className={({ isActive }) => `${navBase} ${isActive ? active : inactive}`}>
          SRE
        </NavLink>
        <NavLink to="/compliance" className={({ isActive }) => `${navBase} ${isActive ? active : inactive}`}>
          Compliance
        </NavLink>
        <div className="ml-auto">
          <button
            onClick={() => setDark((d) => !d)}
            className="p-2 rounded-lg text-gray-500 hover:text-gray-800 dark:text-gray-400 dark:hover:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
            aria-label="Toggle dark mode"
          >
            {dark ? <Sun size={18} /> : <Moon size={18} />}
          </button>
        </div>
      </nav>
      <main>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/audit" element={<AuditLog />} />
          <Route path="/observatory" element={<PolicyObservatory />} />
          <Route path="/agents" element={<AgentHealth />} />
          <Route path="/approvals" element={<Approvals />} />
          <Route path="/dept/:deptId" element={<DeptOverview />} />
          <Route path="/agents/:agentId" element={<AgentDetail />} />
          <Route path="/setup" element={<SetupWizard />} />
          <Route path="/trust-map" element={<TrustMap />} />
          <Route path="/runtime" element={<RuntimeRings />} />
          <Route path="/sre" element={<SREConsole />} />
          <Route path="/compliance" element={<Compliance />} />
        </Routes>
      </main>
    </div>
  );
}
