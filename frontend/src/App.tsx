import ResearchTab from "./components/ResearchTab";
import ProposalsTab from "./components/ProposalsTab";

export default function App() {
  return <main className="min-h-screen bg-slate-950 p-8 text-slate-100"><div className="mx-auto max-w-5xl space-y-12"><ResearchTab /><ProposalsTab /></div></main>;
}
