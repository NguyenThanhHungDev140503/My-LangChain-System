import { useEffect, useState } from "react";
import { Activity, FileClock, FlaskConical, ShieldCheck } from "lucide-react";
import { api, User } from "./api/client";
import AuditTab from "./components/AuditTab";
import Header from "./components/Header";
import LoginModal from "./components/LoginModal";
import ProposalsTab from "./components/ProposalsTab";
import ResearchTab from "./components/ResearchTab";

type Tab = "research" | "proposals" | "audit";
export default function App() {
  const [user, setUser] = useState<User | null>(null); const [tab, setTab] = useState<Tab>("research"); const [health, setHealth] = useState({ live: false, ready: false, model: "unknown" });
  useEffect(() => { api.me().then(setUser).catch(() => setUser(null)); const check = () => api.health().then(([live, ready]) => setHealth({ live: live.status === "ok", ready: ready.status === "ok", model: live.model })).catch(() => setHealth({ live: false, ready: false, model: "offline" })); check(); const timer = window.setInterval(check, 10000); return () => window.clearInterval(timer); }, []);
  if (!user) return <LoginModal onLogin={setUser} />;
  const tabs = [{ id: "research" as const, label: "Research", icon: FlaskConical }, { id: "proposals" as const, label: "Proposals", icon: ShieldCheck }, { id: "audit" as const, label: "Audit log", icon: FileClock }];
  return <div className="min-h-screen bg-slate-950 text-slate-100"><Header user={user} health={health} onLogout={() => { void api.logout().finally(() => setUser(null)); }} /><main className="mx-auto max-w-6xl px-5 py-8"><nav className="mb-8 flex gap-1 border-b border-slate-800/80">{tabs.map(({ id, label, icon: Icon }) => <button key={id} onClick={() => setTab(id)} className={`flex items-center gap-2 border-b-2 px-4 py-3 text-sm font-medium transition ${tab === id ? "border-indigo-400 text-white" : "border-transparent text-slate-500 hover:text-slate-300"}`}><Icon size={16} />{label}</button>)}</nav>{tab === "research" && <ResearchTab />}{tab === "proposals" && <ProposalsTab />}{tab === "audit" && <AuditTab />}</main><footer className="mx-auto flex max-w-6xl items-center gap-2 px-5 pb-8 font-mono text-[10px] uppercase tracking-widest text-slate-700"><Activity size={12} />Cookie-authenticated / polling-compatible / evidence-first</footer></div>;
}
