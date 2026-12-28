import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";

const root = process.argv[2];
const output = process.argv[3];

const { Workspace } = await import(
  pathToFileURL(path.join(root, "src/mcp/tools.js")).href
);
const { projectTools } = await import(
  pathToFileURL(path.join(root, "src/mcp/registry.js")).href
);

const tools = projectTools(new Workspace([root]));
const names = new Set();
const rows = [];

for (const tool of tools) {
  if (names.has(tool.name)) {
    rows.push({
      kind: "DUPLICATE_TOOL_NAME",
      name: tool.name
    });
  }
  names.add(tool.name);

  rows.push({
    kind: "TOOL",
    name: tool.name,
    title: tool.title ?? "",
    annotations: tool.annotations ?? null,
    schema: tool.inputSchema ?? null,
    handler: typeof tool.handler === "function"
      ? Function.prototype.toString.call(tool.handler).slice(0, 1800)
      : null
  });
}

const sourceRoot = path.join(root, "src/mcp");
const files = (await fs.readdir(sourceRoot))
  .filter(name => name.endsWith(".js"))
  .sort();

const writePattern =
  /\b(?:writeFile|writeFileSync|appendFile|appendFileSync|mkdir|mkdirSync|rename|renameSync|copyFile|copyFileSync|rm|rmSync|unlink|unlinkSync|createWriteStream|writeSkeletonJson|writeSkeletonBinary|unzip)\s*\(/g;

for (const file of files) {
  const full = path.join(sourceRoot, file);
  const source = await fs.readFile(full, "utf8");
  const lines = source.split(/\r?\n/);

  for (let i = 0; i < lines.length; i++) {
    if (writePattern.test(lines[i])) {
      rows.push({
        kind: "WRITE_SITE",
        file,
        line: i + 1,
        text: lines[i].trim()
      });
    }
    writePattern.lastIndex = 0;
  }
}

const report = [
  "RIGBY2D V4.2 BOUNDARY INVENTORY",
  `PROJECT: ${root}`,
  `REGISTERED_TOOL_COUNT: ${tools.length}`,
  `UNIQUE_TOOL_NAME_COUNT: ${names.size}`,
  "",
  ...rows.map(row => JSON.stringify(row))
].join("\n");

await fs.writeFile(output, report, "utf8");
console.log(report);
console.log(`\nREPORT: ${output}`);
