"use client";

import "../../workspace.css";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { useParams } from "next/navigation";
import CodeEditor from "../../../components/CodeEditor";
import GraphExplorer, { type GraphData } from "../../../components/GraphExplorer";

const API = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8080/api/v1";

type Execution = { id: string; engineId: string; status: string; outputDirectory: string; toolVersion?: string; durationMs?: number; outputBytes?: number; errorSummary?: string };
type Run = { id: string; targetId: string; status: string; engineIds: string[]; inputSha256: string; createdAt: string; executions: Execution[] };
type FileItem = { path: string; sizeBytes: number; sha256: string | null; mediaType: string; category: string; previewable: boolean };
type GraphInfo = { path: string; graphType: string; engineId: string; nodeCount: number; edgeCount: number; sha256: string | null };
type Annotation = { annotationId: string; runId: string; engineId: string; evidencePath: string; evidenceSha256: string; claimType: string; severity: string; title: string; notes: string; confidence: string; validationStatus: string; reviewer: string; createdAt: string; updatedAt: string };
type Dossier = { run: Run; files: FileItem[]; graphs: GraphInfo[]; totalBytes: number; observationCount: number; annotations: Annotation[] };
type Preview = { path: string; content: string; language: string; sha256: string; sizeBytes: number; secretsMasked: boolean; lineCount: number };
type Observation = { observationId: string; engineId: string; capabilityClass: string; itemType: string; title: string; observedValue: string; canonicalKey: string; confidence: string; evidencePath: string; evidenceSha256: string };
type SearchHit = { path: string; lineNumber: number; excerpt: string; engineId: string; sha256: string };
type RunOption = { runId: string; targetId: string; status: string; createdAt: string };
type Comparison = {
  sameInputHash: boolean;
  fileChanges: { added: Array<Record<string, unknown>>; removed: Array<Record<string, unknown>>; changed: Array<Record<string, unknown>>; unchanged: number; addedCount: number; removedCount: number; changedCount: number };
  observationChanges: { added: Observation[]; removed: Observation[]; addedCount: number; removedCount: number };
  limitations: string[];
};
type AnnotationForm = { claimType: string; severity: string; title: string; notes: string; confidence: string; validationStatus: string; reviewer: string; engineId: string; evidencePath: string; evidenceSha256: string };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API + path, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error((body as { message?: string }).message || "Request failed (" + response.status + ")");
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
function bytes(value: number): string {
  if (value < 1024) return value + " B";
  if (value < 1024 * 1024) return (value / 1024).toFixed(1) + " KB";
  if (value < 1024 * 1024 * 1024) return (value / 1024 / 1024).toFixed(1) + " MB";
  return (value / 1024 / 1024 / 1024).toFixed(2) + " GB";
}
function date(value?: string): string { return value ? new Date(value).toLocaleString() : "—"; }
function tone(value: string): string {
  if (["succeeded","confirmed","high"].includes(value)) return "tone-good";
  if (["failed","timed_out","false_positive","critical"].includes(value)) return "tone-bad";
  if (["running","queued","partial","needs_more_evidence","medium"].includes(value)) return "tone-warn";
  return "tone-neutral";
}
function emptyForm(path = "", hash = "", engine = ""): AnnotationForm {
  return { claimType:"observation", severity:"not_assessed", title:"", notes:"", confidence:"unknown",
    validationStatus:"unreviewed", reviewer:"", engineId:engine, evidencePath:path, evidenceSha256:hash };
}

export default function WorkspacePage() {
  const params = useParams<{ runId: string }>();
  const runId = params.runId;
  const [dossier,setDossier] = useState<Dossier|null>(null);
  const [files,setFiles] = useState<FileItem[]>([]);
  const [graphs,setGraphs] = useState<GraphInfo[]>([]);
  const [annotations,setAnnotations] = useState<Annotation[]>([]);
  const [observations,setObservations] = useState<Observation[]>([]);
  const [runOptions,setRunOptions] = useState<RunOption[]>([]);
  const [selectedPath,setSelectedPath] = useState("");
  const [preview,setPreview] = useState<Preview|null>(null);
  const [selectedGraphPath,setSelectedGraphPath] = useState("");
  const [graph,setGraph] = useState<GraphData|null>(null);
  const [tab,setTab] = useState("overview");
  const [fileFilter,setFileFilter] = useState("");
  const [query,setQuery] = useState("");
  const [engineFilter,setEngineFilter] = useState("");
  const [confidenceFilter,setConfidenceFilter] = useState("");
  const [searchHits,setSearchHits] = useState<SearchHit[]>([]);
  const [compareAgainst,setCompareAgainst] = useState("");
  const [comparison,setComparison] = useState<Comparison|null>(null);
  const [form,setForm] = useState<AnnotationForm>(emptyForm());
  const [editing,setEditing] = useState("");
  const [busy,setBusy] = useState(false);
  const [loading,setLoading] = useState(false);
  const [message,setMessage] = useState("");
  const [error,setError] = useState("");

  const refresh = useCallback(async () => {
    const results = await Promise.all([
      api<Dossier>("/runs/" + runId + "/dossier"),
      api<GraphInfo[]>("/runs/" + runId + "/graphs"),
      api<Observation[]>("/runs/" + runId + "/observations?limit=500"),
      api<Annotation[]>("/runs/" + runId + "/annotations"),
      api<RunOption[]>("/runs/" + runId + "/comparison-options"),
    ]);
    const summary = results[0];
    setDossier(summary); setFiles(summary.files); setGraphs(results[1]);
    setObservations(results[2]); setAnnotations(results[3]);
    setRunOptions(results[4].filter(item => item.targetId === summary.run.targetId));
    setSelectedPath(current => current && summary.files.some(file => file.path === current)
      ? current : (summary.files.find(file => file.previewable)?.path || ""));
    setSelectedGraphPath(current => current && results[1].some(item => item.path === current)
      ? current : (results[1][0]?.path || ""));
  }, [runId]);

  const loadPreview = useCallback(async (path: string, reveal = false) => {
    setSelectedPath(path); setLoading(true); setError("");
    try {
      const result = await api<Preview>("/runs/" + runId + "/preview?path=" +
        encodeURIComponent(path) + "&revealSecrets=" + String(reveal));
      setPreview(result);
    } catch (reason) {
      setPreview(null); setError(reason instanceof Error ? reason.message : "Could not load preview.");
    } finally { setLoading(false); }
  }, [runId]);

  const loadGraph = useCallback(async (path: string) => {
    setSelectedGraphPath(path);
    if (!path) { setGraph(null); return; }
    try {
      setGraph(await api<GraphData>("/runs/" + runId + "/graph?path=" + encodeURIComponent(path)));
    } catch (reason) {
      setGraph(null); setError(reason instanceof Error ? reason.message : "Could not load graph.");
    }
  }, [runId]);

  useEffect(() => { refresh().catch(reason => setError(String(reason))); }, [refresh]);
  useEffect(() => {
    if (selectedPath && !preview) loadPreview(selectedPath).catch(() => undefined);
  }, [selectedPath, preview, loadPreview]);
  useEffect(() => {
    if (selectedGraphPath && !graph) loadGraph(selectedGraphPath).catch(() => undefined);
  }, [selectedGraphPath, graph, loadGraph]);

  const filteredFiles = useMemo(() => files.filter(file => {
    const needle = fileFilter.trim().toLowerCase();
    return !needle || file.path.toLowerCase().includes(needle) || file.category.toLowerCase().includes(needle);
  }), [files,fileFilter]);
  const engineIds = useMemo(() => dossier?.run.executions.map(item => item.engineId) || [], [dossier]);
  const reportUrl = (format: string) => API + "/runs/" + runId + "/report?format=" + format;
  const downloadUrl = (path: string) => API + "/runs/" + runId + "/file?path=" + encodeURIComponent(path);

  async function searchFiles(event: FormEvent) {
    event.preventDefault(); if (query.trim().length < 2) return;
    setBusy(true); setError("");
    try {
      const search = new URLSearchParams({ q:query.trim(), limit:"100" });
      if (engineFilter) search.set("engineId",engineFilter);
      setSearchHits(await api<SearchHit[]>("/runs/" + runId + "/search?" + search.toString()));
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Search failed."); }
    finally { setBusy(false); }
  }

  async function filterObservations() {
    setBusy(true); setError("");
    try {
      const search = new URLSearchParams({ limit:"1000" });
      if (query) search.set("query",query);
      if (engineFilter) search.set("engineId",engineFilter);
      if (confidenceFilter) search.set("confidence",confidenceFilter);
      setObservations(await api<Observation[]>("/runs/" + runId + "/observations?" + search.toString()));
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not filter observations."); }
    finally { setBusy(false); }
  }

  function newAnnotation(path = selectedPath, hash = preview?.sha256 || "", engine = path.startsWith("engines/") ? path.split("/")[1] : "") {
    setEditing(""); setForm(emptyForm(path,hash,engine)); setTab("annotations");
  }
  function editAnnotation(item: Annotation) {
    setEditing(item.annotationId);
    setForm({ claimType:item.claimType,severity:item.severity,title:item.title,notes:item.notes || "",
      confidence:item.confidence,validationStatus:item.validationStatus,reviewer:item.reviewer || "",
      engineId:item.engineId || "",evidencePath:item.evidencePath,evidenceSha256:item.evidenceSha256 });
    setTab("annotations");
  }

  async function saveAnnotation(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setMessage("");
    try {
      const suffix = editing ? "/annotations/" + editing : "/annotations";
      const result = await api<Annotation>("/runs/" + runId + suffix, {
        method: editing ? "PUT" : "POST",
        headers: { "Content-Type":"application/json" }, body: JSON.stringify(form),
      });
      await refresh(); setEditing(""); setMessage("Annotation saved; evidence hash verified (" + result.annotationId.slice(0,8) + ").");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save annotation."); }
    finally { setBusy(false); }
  }

  async function removeAnnotation(id: string) {
    if (!window.confirm("Delete this analyst annotation?")) return;
    setBusy(true);
    try { await api<void>("/runs/" + runId + "/annotations/" + id,{method:"DELETE"}); await refresh(); setMessage("Annotation deleted."); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not delete annotation."); }
    finally { setBusy(false); }
  }

  async function compare(event: FormEvent) {
    event.preventDefault(); if (!compareAgainst) return;
    setBusy(true); setError("");
    try {
      setComparison(await api<Comparison>("/runs/" + runId + "/compare?against=" + encodeURIComponent(compareAgainst)));
    } catch (reason) { setComparison(null); setError(reason instanceof Error ? reason.message : "Comparison failed."); }
    finally { setBusy(false); }
  }

  if (!dossier) return <main className="workspace-shell"><div className="panel"><h1>Loading workspace…</h1>{error && <p className="error">{error}</p>}</div></main>;
  const run = dossier.run;

  return (
    <main className="workspace-shell">
      <header className="workspace-header">
        <div><div className="pill">Phase 5 · Architecture explorer and professional dossier</div>
          <h1>Analysis workspace</h1><p>{run.id} · Target {run.targetId}</p></div>
        <div className="row"><a href="/" className="muted">Android workbench</a>
          <a href={API + "/runs/" + runId + "/files"} target="_blank" rel="noreferrer" className="secondary-link">Raw inventory</a>
          <button type="button" className="secondary-button" onClick={() => refresh().catch(reason => setError(String(reason)))}>Refresh</button></div>
      </header>
      {message && <div className="notice-success">{message}</div>}
      {error && <div className="notice-error">{error}</div>}

      <section className="workspace-summary">
        <div className="summary-main">
          <div className="summary-status"><span className={"status-chip " + tone(run.status)}>{run.status}</span>
            <span className="muted">Created {date(run.createdAt)}</span></div>
          <h2>Evidence-first project dossier</h2>
          <p>Inspect engine output, follow graph edges to source evidence, compare builds and record analyst-reviewed claims.</p>
          <div className="hash-line"><span>Input SHA-256</span><code>{run.inputSha256}</code></div>
        </div>
        <div className="summary-metrics">
          <div><strong>{run.executions.length}</strong><span>Engine runs</span></div>
          <div><strong>{files.length.toLocaleString()}</strong><span>Files</span></div>
          <div><strong>{graphs.length}</strong><span>Graphs</span></div>
          <div><strong>{dossier.observationCount.toLocaleString()}</strong><span>Observations</span></div>
          <div><strong>{bytes(dossier.totalBytes)}</strong><span>Output size</span></div>
          <div><strong>{annotations.length}</strong><span>Annotations</span></div>
        </div>
      </section>

      <nav className="workspace-tabs" aria-label="Workspace sections">
        {["overview","files","graphs","observations","annotations","compare"].map(item => (
          <button key={item} className={tab === item ? "active" : ""} onClick={() => setTab(item)}>
            {item === "compare" ? "Build comparison" : item.charAt(0).toUpperCase() + item.slice(1)}
          </button>
        ))}
      </nav>

      {tab === "overview" && <section className="workspace-grid">
        <div className="panel stack"><div className="panel-heading"><div><h2>Execution matrix</h2><p>Independent tool runs and completion state.</p></div></div>
          {run.executions.map(execution => <div className="execution-row" key={execution.id}>
            <div><strong>{execution.engineId}</strong><p className="muted">{execution.toolVersion || "Version unavailable"} · {execution.durationMs ?? "—"} ms · {bytes(execution.outputBytes || 0)}</p></div>
            <span className={"status-chip " + tone(execution.status)}>{execution.status}</span>
            {execution.errorSummary && <p className="error execution-error">{execution.errorSummary}</p>}
          </div>)}
        </div>
        <div className="panel stack"><div className="panel-heading"><div><h2>Professional dossier</h2><p>Download evidence-rich report formats.</p></div></div>
          <div className="report-actions"><a href={reportUrl("json")} className="report-link">Evidence JSON</a>
            <a href={reportUrl("markdown")} className="report-link">Technical Markdown</a>
            <a href={reportUrl("sarif")} className="report-link">SARIF 2.1.0</a></div>
          <div className="callout-note">SARIF contains only analyst-confirmed findings with evidence hashes that still match their run artifacts. Observations and hypotheses remain separate.</div>
          <h3>Recent annotations</h3>
          {annotations.slice(0,5).map(item => <button key={item.annotationId} className="annotation-summary" onClick={() => editAnnotation(item)}>
            <span><strong>{item.title}</strong><small>{item.claimType} · {item.validationStatus} · {item.severity}</small></span>
            <span className={"status-chip " + tone(item.validationStatus)}>{item.validationStatus}</span></button>)}
          {!annotations.length && <p className="muted">No analyst annotations yet.</p>}
        </div>
      </section>}

      {tab === "files" && <section className="workspace-grid files-workspace">
        <div className="panel file-browser"><div className="panel-heading"><div><h2>Artifact explorer</h2><p>{filteredFiles.length} of {files.length} artifacts</p></div></div>
          <input aria-label="Filter files" value={fileFilter} onChange={event => setFileFilter(event.target.value)} placeholder="Filter files, engines, categories…" />
          <form className="file-search" onSubmit={searchFiles}>
            <input aria-label="Search artifact contents" value={query} onChange={event=>setQuery(event.target.value)} placeholder="Search text in artifacts…" />
            <select aria-label="Search engine" value={engineFilter} onChange={event=>setEngineFilter(event.target.value)}>
              <option value="">All engines</option>{engineIds.map(id=><option key={id}>{id}</option>)}
            </select>
            <button type="submit" disabled={busy || query.trim().length < 2}>Search</button>
          </form>
          {searchHits.length > 0 && <div className="search-hit-list">
            <div className="muted">{searchHits.length} search hit(s)</div>
            {searchHits.map((hit,index)=><button type="button" className="search-hit" key={hit.path+":"+hit.lineNumber+":"+index}
              onClick={()=>loadPreview(hit.path).catch(()=>undefined)}>
              <strong>{hit.path}:{hit.lineNumber}</strong><small>{hit.excerpt}</small>
            </button>)}
          </div>}
          <div className="file-list">{filteredFiles.map(file => <button key={file.path}
            className={"file-row " + (selectedPath === file.path ? "selected" : "")}
            onClick={() => file.previewable && loadPreview(file.path)}>
            <span className="file-icon">{file.category === "code" ? "⌘" : file.category === "graph" ? "◇" : "▤"}</span>
            <span className="file-name">{file.path}</span><span className="file-size">{bytes(file.sizeBytes)}</span>
          </button>)}</div>
        </div>
        <div className="panel editor-workspace">
          {preview ? <><div className="evidence-toolbar">
            <span>{preview.lineCount} lines · {bytes(preview.sizeBytes)} · SHA-256 {preview.sha256.slice(0,16)}…</span>
            <div className="row"><a href={downloadUrl(preview.path)} className="secondary-link">Download</a>
              <button className="secondary-button" onClick={() => newAnnotation(preview.path,preview.sha256)}>Annotate</button></div>
          </div><CodeEditor value={preview.content} language={preview.language} path={preview.path}
            secretsMasked={preview.secretsMasked} revealAllowed={true} onReveal={() => loadPreview(preview.path,true)} /></> :
            <div className="empty-state">{loading ? "Loading preview…" : "Select a text artifact. Binary artifacts remain downloadable."}</div>}
        </div>
      </section>}

      {tab === "graphs" && <section className="panel stack">
        <div className="panel-heading"><div><h2>Architecture explorer</h2><p>Select graph nodes and edges to open their evidence in the artifact viewer.</p></div></div>
        {graphs.length ? <><div className="graph-selection">
          <select aria-label="Graph artifact" value={selectedGraphPath} onChange={event => loadGraph(event.target.value)}>
            {graphs.map(item => <option value={item.path} key={item.path}>{item.graphType} · {item.engineId} · {item.path}</option>)}</select>
          <span className="muted">{graphs.length} graph artifact(s)</span></div>
          {graph && <GraphExplorer graph={graph} onEvidence={path => {setTab("files");loadPreview(path).catch(() => undefined);}} />}</> :
          <div className="empty-state">No structured graph artifacts were produced by the selected engines.</div>}
      </section>}

      {tab === "observations" && <section className="panel stack">
        <div className="panel-heading"><div><h2>Normalized observations</h2><p>Engine outputs remain observations until analyst review establishes a finding.</p></div></div>
        <form className="filter-bar" onSubmit={event => {event.preventDefault();filterObservations();}}>
          <input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search title, value or capability…" />
          <select value={engineFilter} onChange={event => setEngineFilter(event.target.value)}><option value="">All engines</option>{engineIds.map(id=><option key={id}>{id}</option>)}</select>
          <select value={confidenceFilter} onChange={event => setConfidenceFilter(event.target.value)}><option value="">Any confidence</option>{["high","medium","low","unknown"].map(x=><option key={x}>{x}</option>)}</select>
          <button type="submit" disabled={busy}>Apply filters</button>
        </form>
        <div className="table-scroll"><table className="workspace-table"><thead><tr><th>Engine</th><th>Capability</th><th>Observation</th><th>Confidence</th><th>Evidence</th></tr></thead>
          <tbody>{observations.map((item,index)=><tr key={item.observationId || item.engineId + "-" + index}>
            <td>{item.engineId}</td><td>{item.capabilityClass}</td><td><strong>{item.title}</strong><small>{item.observedValue}</small><code>{item.canonicalKey}</code></td>
            <td><span className={"status-chip " + tone(item.confidence)}>{item.confidence}</span></td>
            <td><button className="text-button" onClick={() => {setTab("files");loadPreview(item.evidencePath).catch(() => undefined);}}>Open evidence</button>
              <button className="text-button" onClick={() => newAnnotation(item.evidencePath,item.evidenceSha256,item.engineId)}>Annotate</button></td>
          </tr>)}</tbody></table></div>
        <p className="muted">Loaded {observations.length} observation(s); maximum 1,000 per request.</p>
      </section>}

      {tab === "annotations" && <section className="workspace-grid">
        <div className="panel stack"><div className="panel-heading"><div><h2>{editing ? "Edit annotation" : "Create analyst annotation"}</h2>
          <p>Evidence SHA-256 is rechecked before saving.</p></div></div>
          <form className="annotation-form" onSubmit={saveAnnotation}>
            <label>Claim type<select value={form.claimType} onChange={event=>setForm(old=>({...old,claimType:event.target.value}))}>
              <option value="observation">Observation</option><option value="hypothesis">Hypothesis</option><option value="finding">Finding</option></select></label>
            <label>Title<input required maxLength={300} value={form.title} onChange={event=>setForm(old=>({...old,title:event.target.value}))} /></label>
            <div className="form-pair">
              <label>Severity<select value={form.severity} onChange={event=>setForm(old=>({...old,severity:event.target.value}))}>{["not_assessed","informational","low","medium","high","critical"].map(x=><option key={x}>{x}</option>)}</select></label>
              <label>Confidence<select value={form.confidence} onChange={event=>setForm(old=>({...old,confidence:event.target.value}))}>{["unknown","low","medium","high"].map(x=><option key={x}>{x}</option>)}</select></label>
            </div>
            <label>Validation status<select value={form.validationStatus} onChange={event=>setForm(old=>({...old,validationStatus:event.target.value}))}>{["unreviewed","confirmed","false_positive","accepted_risk","needs_more_evidence"].map(x=><option key={x}>{x}</option>)}</select></label>
            <label>Reviewer<input maxLength={200} value={form.reviewer} onChange={event=>setForm(old=>({...old,reviewer:event.target.value}))} placeholder="Analyst identifier" /></label>
            <label>Analyst notes<textarea rows={5} maxLength={4000} value={form.notes} onChange={event=>setForm(old=>({...old,notes:event.target.value}))} /></label>
            <label>Engine ID<input value={form.engineId} onChange={event=>setForm(old=>({...old,engineId:event.target.value}))} placeholder="Optional engine ID" /></label>
            <label>Evidence path<input required value={form.evidencePath} onChange={event=>setForm(old=>({...old,evidencePath:event.target.value}))} /></label>
            <label>Evidence SHA-256<input required value={form.evidenceSha256} onChange={event=>setForm(old=>({...old,evidenceSha256:event.target.value}))} /></label>
            <div className="callout-note">A confirmed finding requires a reviewer, analyst notes and an assessed severity. Only confirmed findings are exported as SARIF results.</div>
            <div className="row"><button disabled={busy}>{busy ? "Saving…" : editing ? "Update annotation" : "Save annotation"}</button>
              {editing && <button type="button" className="secondary-button" onClick={()=>{setEditing("");setForm(emptyForm());}}>Cancel</button>}</div>
          </form>
        </div>
        <div className="panel stack"><div className="panel-heading"><div><h2>Review register</h2><p>{annotations.length} saved annotation(s)</p></div></div>
          {annotations.map(item=><article className="annotation-card" key={item.annotationId}>
            <div className="row"><span className={"status-chip " + tone(item.claimType)}>{item.claimType}</span>
              <span className={"status-chip " + tone(item.validationStatus)}>{item.validationStatus}</span></div>
            <h3>{item.title}</h3><p className="muted">{item.severity} · {item.confidence} confidence · {item.engineId || "Manual"}</p>
            <p>{item.notes}</p><code className="evidence-path">{item.evidencePath}</code>
            <div className="row"><button className="secondary-button" onClick={()=>{setEditing(item.annotationId);setForm({
              claimType:item.claimType,severity:item.severity,title:item.title,notes:item.notes||"",confidence:item.confidence,
              validationStatus:item.validationStatus,reviewer:item.reviewer||"",engineId:item.engineId||"",
              evidencePath:item.evidencePath,evidenceSha256:item.evidenceSha256});}}>Edit</button>
              <button className="danger-button" onClick={()=>{if(window.confirm("Delete this analyst annotation?"))removeAnnotation(item.annotationId);}}>Delete</button></div>
          </article>)}
          {!annotations.length && <p className="muted">No annotations saved for this run.</p>}
        </div>
      </section>}

      {tab === "compare" && <section className="panel stack">
        <div className="panel-heading"><div><h2>Build and version comparison</h2><p>Compare separate runs of this same target using artifact hashes and observation identities.</p></div></div>
        <form className="row" onSubmit={compare}><select value={compareAgainst} onChange={event=>setCompareAgainst(event.target.value)}>
          <option value="">Select another run</option>{runOptions.map(item=><option value={item.runId} key={item.runId}>{item.runId.slice(0,8)} · {item.status} · {date(item.createdAt)}</option>)}</select>
          <button disabled={busy || !compareAgainst}>Compare runs</button></form>
        {comparison && <div className="comparison-result">
          <div className="summary-metrics">
            <div><strong>{comparison.fileChanges.addedCount}</strong><span>Files added</span></div>
            <div><strong>{comparison.fileChanges.removedCount}</strong><span>Files removed</span></div>
            <div><strong>{comparison.fileChanges.changedCount}</strong><span>Files changed</span></div>
            <div><strong>{comparison.observationChanges.addedCount}</strong><span>New observations</span></div>
            <div><strong>{comparison.observationChanges.removedCount}</strong><span>Missing observations</span></div></div>
          <p className="muted">Input artifact hash: {comparison.sameInputHash ? "identical" : "different"}</p>
          <h3>Changed artifacts</h3>{comparison.fileChanges.changed.slice(0,100).map((item,index)=><pre key={index}>{JSON.stringify(item,null,2)}</pre>)}
          <h3>New observations</h3>{comparison.observationChanges.added.slice(0,100).map(item=><div className="result-line" key={item.engineId+"|"+item.canonicalKey}><strong>{item.engineId}</strong> · {item.capabilityClass} · {item.title}<small>{item.canonicalKey}</small></div>)}
          <h3>Removed observations</h3>{comparison.observationChanges.removed.slice(0,100).map(item=><div className="result-line" key={item.engineId+"|"+item.canonicalKey}><strong>{item.engineId}</strong> · {item.capabilityClass} · {item.title}<small>{item.canonicalKey}</small></div>)}
          <details><summary>Comparison limitations</summary><ul>{comparison.limitations.map((item,index)=><li key={index}>{item}</li>)}</ul></details>
        </div>}
      </section>}

      <footer className="workspace-footer"><span>Reconstructed code is not guaranteed to match original source.</span>
        <span>Reports separate observations, hypotheses and analyst-confirmed findings.</span></footer>
    </main>
  );
}
