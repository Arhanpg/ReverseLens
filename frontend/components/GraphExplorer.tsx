"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape from "cytoscape";
import {
  Background, Controls, MiniMap, ReactFlow, type Edge, type Node,
} from "@xyflow/react";

export type GraphNode = {
  id: string;
  label: string;
  nodeType: string;
  evidencePath: string;
  evidenceSha256: string;
  attributes: Record<string, unknown>;
};
export type GraphEdge = {
  id: string;
  source: string;
  target: string;
  label: string;
  edgeType: string;
  evidencePath: string;
  evidenceSha256: string;
  validationStatus: string;
  attributes: Record<string, unknown>;
};
export type GraphData = {
  path: string;
  graphType: string;
  engineId: string;
  sha256: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  limitations: string[];
};

type Props = {
  graph: GraphData | null;
  onEvidence: (path: string) => void;
};

export default function GraphExplorer({ graph, onEvidence }: Props) {
  const container = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);
  const [mode, setMode] = useState<"cytoscape" | "reactflow">("cytoscape");
  const [selected, setSelected] = useState("");
  const flowNodes = useMemo<Node[]>(() => {
    if (!graph) return [];
    return graph.nodes.map((node, index) => ({
      id: node.id,
      position: { x: (index % 4) * 230 + 25, y: Math.floor(index / 4) * 150 + 25 },
      data: { label: node.label },
      type: "default",
    }));
  }, [graph]);
  const flowEdges = useMemo<Edge[]>(() => {
    if (!graph) return [];
    return graph.edges.filter(edge =>
      graph.nodes.some(node => node.id === edge.source) &&
      graph.nodes.some(node => node.id === edge.target)
    ).map(edge => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      label: edge.label || edge.edgeType,
      animated: false,
      data: { evidencePath: edge.evidencePath },
    }));
  }, [graph]);

  useEffect(() => {
    if (!container.current || !graph || mode !== "cytoscape") return;
    const elements: cytoscape.ElementDefinition[] = [
      ...graph.nodes.map(node => ({
        data: {
          id: node.id,
          label: node.label,
          nodeType: node.nodeType,
          evidencePath: node.evidencePath,
          evidenceSha256: node.evidenceSha256,
        },
      })),
      ...graph.edges.filter(edge =>
        graph.nodes.some(node => node.id === edge.source) &&
        graph.nodes.some(node => node.id === edge.target)
      ).map(edge => ({
        data: {
          id: edge.id,
          source: edge.source,
          target: edge.target,
          label: edge.label || edge.edgeType,
          evidencePath: edge.evidencePath,
          evidenceSha256: edge.evidenceSha256,
          validationStatus: edge.validationStatus,
        },
      })),
    ];
    const cy = cytoscape({
      container: container.current,
      elements,
      layout: { name: "cose", animate: false, fit: true, padding: 32 },
      minZoom: 0.08,
      maxZoom: 3,
      wheelSensitivity: 0.2,
      style: [
        { selector: "node", style: {
          "background-color": "#2e789f",
          "border-width": 1,
          "border-color": "#84c9e9",
          "label": "data(label)",
          "color": "#e8f4ff",
          "font-size": 10,
          "text-wrap": "wrap",
          "text-max-width": 120,
          "text-valign": "center",
          "text-halign": "center",
          "width": 42,
          "height": 42,
        } },
        { selector: "edge", style: {
          "width": 1.4,
          "line-color": "#52718e",
          "target-arrow-color": "#84c9e9",
          "target-arrow-shape": "triangle",
          "curve-style": "bezier",
          "label": "data(label)",
          "font-size": 8,
          "color": "#b5c7dc",
          "text-background-opacity": 0.8,
          "text-background-color": "#101b2b",
        } },
        { selector: ":selected", style: {
          "border-width": 3,
          "border-color": "#ffd16c",
          "line-color": "#ffd16c",
          "target-arrow-color": "#ffd16c",
        } },
      ] as cytoscape.StylesheetCSS[],
    });
    cy.on("tap", "node", event => {
      const node = event.target;
      const path = String(node.data("evidencePath") || "");
      setSelected(String(node.data("label") || node.id()));
      if (path) onEvidence(path);
    });
    cy.on("tap", "edge", event => {
      const edge = event.target;
      const path = String(edge.data("evidencePath") || "");
      setSelected(String(edge.data("label") || edge.id()));
      if (path) onEvidence(path);
    });
    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [graph, mode, onEvidence]);

  if (!graph) return <div className="empty-state">Select a graph artifact to explore its structure.</div>;

  const graphReady = graph.nodes.length > 0 && graph.edges.length > 0;
  return (
    <div className="graph-explorer">
      <div className="graph-toolbar">
        <span className="muted">{graph.graphType || "Graph"} · {graph.engineId} · {graph.nodes.length} nodes · {graph.edges.length} edges</span>
        <div className="segmented">
          <button className={mode === "cytoscape" ? "active" : ""} onClick={() => setMode("cytoscape")}>Cytoscape</button>
          <button className={mode === "reactflow" ? "active" : ""} onClick={() => setMode("reactflow")}>Architecture</button>
        </div>
      </div>
      {mode === "cytoscape" ? (
        <div ref={container} className="cytoscape-canvas" role="img" aria-label="Interactive graph; select a node or edge to inspect source evidence." />
      ) : (
        <div className="reactflow-canvas">
          <ReactFlow
            nodes={flowNodes}
            edges={flowEdges}
            fitView
            fitViewOptions={{ padding: 0.15 }}
            nodesConnectable={false}
            nodesDraggable
            elementsSelectable
            onNodeClick={(_, node) => {
              const original = graph.nodes.find(item => item.id === node.id);
              setSelected(node.data.label as string);
              if (original?.evidencePath) onEvidence(original.evidencePath);
            }}
            onEdgeClick={(_, edge) => {
              const original = graph.edges.find(item => item.id === edge.id);
              setSelected(edge.label?.toString() || edge.id);
              if (original?.evidencePath) onEvidence(original.evidencePath);
            }}
          >
            <Background />
            <MiniMap />
            <Controls />
          </ReactFlow>
        </div>
      )}
      <div className="graph-footer">
        <span>Selected: {selected || "None"}</span>
        <span className="muted">Static graph evidence only — not a runtime trace.</span>
      </div>
      {graph.limitations?.length > 0 && (
        <details className="graph-limitations">
          <summary>Graph limitations</summary>
          <ul>{graph.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>
        </details>
      )}
      {!graphReady && <p className="muted">This artifact has no connected edges; isolated nodes are still displayed.</p>}
    </div>
  );
}
