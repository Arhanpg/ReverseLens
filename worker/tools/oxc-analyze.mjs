import fs from "node:fs";
import path from "node:path";
import { parseSync } from "oxc-parser";

const [inputPath, outputPath] = process.argv.slice(2);
if (!inputPath || !outputPath) {
  process.stderr.write("usage: oxc-analyze.mjs <input.js> <output.json>\n");
  process.exit(2);
}
const source = fs.readFileSync(inputPath, "utf8");
const extension = path.extname(inputPath).toLowerCase();
const lang = extension === ".ts" || extension === ".tsx" ? "ts" : "js";
const parsed = parseSync(path.basename(inputPath), source, { lang, sourceType: "unambiguous" });
const imports = [];
const exports = [];
const declarations = [];
const counts = {};
for (const node of parsed.program.body || []) {
  counts[node.type] = (counts[node.type] || 0) + 1;
  if (node.type === "ImportDeclaration") imports.push({ source: node.source?.value ?? null });
  if (node.type.startsWith("Export")) exports.push(node.type);
  if (["FunctionDeclaration", "ClassDeclaration", "VariableDeclaration"].includes(node.type)) {
    const declaration = node.declarations?.[0]?.id?.name ?? node.id?.name ?? null;
    if (declaration) declarations.push({ type: node.type, name: declaration });
  }
}
const report = {
  schema_version: "1.0.0",
  parser: "oxc-parser",
  input_file: path.basename(inputPath),
  input_bytes: Buffer.byteLength(source),
  language: lang,
  top_level_node_counts: counts,
  imports,
  exports,
  declarations,
  diagnostics: (parsed.errors || []).map((item) => ({
    code: item.code ?? "parse_error",
    message: String(item.message ?? "Parse error").slice(0, 500),
  })),
  parsed: (parsed.errors || []).length === 0,
  limitations: ["AST structure is not source recovery; symbol names and structure reflect the captured bundle."],
};
fs.mkdirSync(path.dirname(outputPath), { recursive: true });
fs.writeFileSync(outputPath, JSON.stringify(report, null, 2));
if (!report.parsed) process.exitCode = 1;
