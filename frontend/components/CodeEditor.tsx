"use client";

import dynamic from "next/dynamic";

const MonacoEditor = dynamic(() => import("@monaco-editor/react"), {
  ssr: false,
  loading: () => <div className="editor-loading">Loading read-only code viewer…</div>,
});

type Props = {
  value: string;
  language: string;
  path: string;
  onReveal?: () => void;
  secretsMasked: boolean;
  revealAllowed: boolean;
};

export default function CodeEditor({
  value, language, path, onReveal, secretsMasked, revealAllowed,
}: Props) {
  return (
    <section className="editor-panel">
      <div className="editor-toolbar">
        <div className="editor-path" title={path}>{path}</div>
        <div className="editor-actions">
          {secretsMasked && <span className="muted">Potential secrets masked</span>}
          {revealAllowed && secretsMasked && <button className="secondary-button" type="button" onClick={onReveal}>Reveal this file</button>}
          {!secretsMasked && <span className="warning-inline">Secret reveal enabled for this file</span>}
          <span className="readonly-label">READ ONLY</span>
        </div>
      </div>
      <MonacoEditor
        height="min(68vh, 760px)"
        language={language}
        value={value}
        theme="vs-dark"
        options={{
          readOnly: true,
          domReadOnly: true,
          minimap: { enabled: true },
          scrollBeyondLastLine: false,
          automaticLayout: true,
          wordWrap: "off",
          lineNumbers: "on",
          folding: true,
          glyphMargin: false,
          contextmenu: true,
          renderLineHighlight: "line",
          fontSize: 12,
          tabSize: 2,
          smoothScrolling: true,
          overviewRulerBorder: false,
        }}
      />
    </section>
  );
}
