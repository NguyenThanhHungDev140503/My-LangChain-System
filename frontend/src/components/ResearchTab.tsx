import { useState } from "react";
import { AlertTriangle, Check, Clipboard, Download, ExternalLink, LoaderCircle, Search, X } from "lucide-react";
import ReactMarkdown from "react-markdown";
import { api, Citation, ResearchResult } from "../api/client";

export default function ResearchTab() {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<ResearchResult | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    setLoading(true); setError("");
    try { setResult(await api.research(query.trim())); }
    catch (err) { setError(err instanceof Error ? err.message : "Research request failed"); }
    finally { setLoading(false); }
  }

  async function copyAnswer() {
    if (!result) return;
    await navigator.clipboard.writeText(result.answer);
    setCopied(true); window.setTimeout(() => setCopied(false), 1600);
  }

  function exportResult() {
    if (!result) return;
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob); const link = document.createElement("a");
    link.href = url; link.download = `research-${result.correlation_id}.json`; link.click(); URL.revokeObjectURL(url);
  }

  return <section className="space-y-5">
    <div className="flex items-end justify-between gap-4">
      <div><p className="eyebrow">Research / grounded synthesis</p><h2 className="mt-2 text-2xl font-semibold tracking-tight text-white">Ask the orchestrator</h2></div>
      <span className="hidden font-mono text-xs text-slate-500 sm:block">POST /api/v1/research</span>
    </div>
    <form onSubmit={submit} className="panel p-4 sm:p-5">
      <label className="eyebrow" htmlFor="research-query">Research prompt</label>
      <textarea id="research-query" value={query} onChange={(event) => setQuery(event.target.value)} className="field mt-3 min-h-28 w-full resize-y" placeholder="What should the retrieval-backed agent investigate?" maxLength={4000} />
      <div className="mt-3 flex items-center justify-between gap-3"><span className="font-mono text-[11px] text-slate-600">{query.length.toLocaleString()} / 4,000 chars</span><button className="action-primary" disabled={loading || !query.trim()}><Search size={16} />{loading ? "Researching" : "Run research"}{loading && <LoaderCircle size={15} className="animate-spin" />}</button></div>
    </form>
    {error && <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">{error}</div>}
    {result && <div className="space-y-4">
      {(result.status !== "complete" || result.uncertainty >= 0.35 || result.reasons.length > 0) && <div className="flex gap-3 rounded-2xl border border-amber-400/30 bg-amber-400/10 p-4 text-sm text-amber-100"><AlertTriangle className="mt-0.5 shrink-0 text-amber-300" size={18} /><div><p className="font-semibold">Treat this answer as uncertain</p><p className="mt-1 text-amber-100/70">Status: {result.status}. Uncertainty: {Math.round(result.uncertainty * 100)}%. {result.reasons.join("; ")}</p></div></div>}
      <article className="panel overflow-hidden"><div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-5 py-4"><div className="flex items-center gap-3"><span className={`h-2 w-2 rounded-full ${result.status === "complete" ? "bg-emerald-400" : "bg-amber-400"}`} /><span className="eyebrow">Answer / {result.status}</span></div><div className="flex gap-2"><button className="action-muted" onClick={copyAnswer}>{copied ? <Check size={14} /> : <Clipboard size={14} />}{copied ? "Copied" : "Copy Markdown"}</button><button className="action-muted" onClick={exportResult}><Download size={14} />Export JSON</button></div></div><div className="prose prose-invert prose-sm max-w-none px-5 py-6 prose-headings:text-white prose-p:text-slate-300 prose-strong:text-white"><ReactMarkdown>{result.answer}</ReactMarkdown></div><div className="flex flex-wrap gap-x-5 gap-y-1 border-t border-slate-800 px-5 py-3 font-mono text-[10px] text-slate-600"><span>correlation {result.correlation_id}</span><span>trace {result.trace_id}</span></div></article>
      <div><div className="mb-3 flex items-center justify-between"><div><p className="eyebrow">Evidence register</p><h3 className="mt-1 font-semibold text-white">{result.citations.length} citations</h3></div><span className="font-mono text-xs text-slate-500">ranked retrieval</span></div><div className="grid gap-3 md:grid-cols-2">{result.citations.map((citation) => <button key={`${citation.source_system}-${citation.source_id_or_uri}`} onClick={() => setSelectedCitation(citation)} className="panel p-4 text-left transition hover:-translate-y-0.5 hover:border-indigo-400/50"><div className="flex items-center justify-between gap-3"><span className={`rounded-full px-2 py-1 font-mono text-[10px] uppercase tracking-wider ${citation.source_system === "lightrag" ? "bg-cyan-400/10 text-cyan-300" : "bg-fuchsia-400/10 text-fuchsia-300"}`}>{citation.source_system}</span><span className="font-mono text-[10px] text-slate-600">#{citation.rank ?? "-"}</span></div><p className="mt-3 truncate text-sm text-slate-300">{citation.source_id_or_uri}</p><p className="mt-2 line-clamp-2 text-xs leading-5 text-slate-500">{citation.excerpt}</p></button>)}</div></div>
    </div>}
    {selectedCitation && <div className="fixed inset-0 z-20 flex items-end justify-center bg-slate-950/80 p-4 backdrop-blur-sm sm:items-center" onClick={() => setSelectedCitation(null)}><div className="panel w-full max-w-lg p-5" onClick={(event) => event.stopPropagation()}><div className="flex items-start justify-between gap-4"><div><p className="eyebrow">Citation detail</p><h3 className="mt-2 break-all font-mono text-sm text-white">{selectedCitation.source_id_or_uri}</h3></div><button className="text-slate-500 hover:text-white" onClick={() => setSelectedCitation(null)}><X size={18} /></button></div><div className="mt-5 rounded-xl bg-slate-950/70 p-4 text-sm leading-6 text-slate-300">{selectedCitation.excerpt}</div><div className="mt-4 flex items-center justify-between font-mono text-[11px] text-slate-500"><span>{selectedCitation.source_system} / rank {selectedCitation.rank ?? "-"}</span>{selectedCitation.score !== null && <span>score {selectedCitation.score.toFixed(3)}</span>}<ExternalLink size={14} /></div></div></div>}
  </section>;
}
