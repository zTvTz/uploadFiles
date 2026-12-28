import fs from "node:fs/promises";
import path from "node:path";
import crypto from "node:crypto";
import { spawnSync } from "node:child_process";

const root = process.argv[2];
const reportPath = process.argv[3];
const sourcePath = path.join(root, "src/mcp/protocol.js");
const testPath = path.join(root, "tests/mcpsecurity.test.js");
const expectedHash = "370141ffcfddebc9d318c103ecea4d5e1e5e839a16857a3e9dbe76563ff160bf";
const hash = (v) => crypto.createHash("sha256").update(v).digest("hex");
const lines = [];
const log = (k, v) => lines.push(`${k}=${v}`);

let original = null;
let changed = false;
let testCreated = false;
let backup = null;

const replacement = String.raw`const isSchemaObject = (value) =>
  value !== null && typeof value === "object" && !Array.isArray(value);

const JSON_SCHEMA_TYPES = new Set([
  "null", "boolean", "object", "array", "number", "integer", "string",
]);

function schemaTypeMatches(value, type) {
  switch (type) {
    case "null": return value === null;
    case "boolean": return typeof value === "boolean";
    case "object": return isObject(value);
    case "array": return Array.isArray(value);
    case "number": return typeof value === "number" && Number.isFinite(value);
    case "integer": return typeof value === "number" && Number.isInteger(value);
    case "string": return typeof value === "string";
    default: return false;
  }
}

function assertSchema(schema, location = "$", depth = 0) {
  if (depth > 64 || !isSchemaObject(schema)) {
    throw new TypeError(\`Invalid tool schema at \${location}\`);
  }

  if (schema.type !== undefined) {
    const types = Array.isArray(schema.type) ? schema.type : [schema.type];
    if (!types.length || types.some((type) => !JSON_SCHEMA_TYPES.has(type))) {
      throw new TypeError(\`Invalid tool schema type at \${location}\`);
    }
  }

  if (schema.properties !== undefined) {
    if (!isSchemaObject(schema.properties)) {
      throw new TypeError(\`Invalid properties schema at \${location}\`);
    }
    for (const [name, child] of Object.entries(schema.properties)) {
      assertSchema(child, \`\${location}.properties.\${name}\`, depth + 1);
    }
  }

  if (schema.required !== undefined &&
      (!Array.isArray(schema.required) ||
       schema.required.some((name) => typeof name !== "string"))) {
    throw new TypeError(\`Invalid required schema at \${location}\`);
  }

  if (schema.additionalProperties !== undefined &&
      typeof schema.additionalProperties !== "boolean") {
    assertSchema(schema.additionalProperties, \`\${location}.additionalProperties\`, depth + 1);
  }

  if (schema.items !== undefined) {
    assertSchema(schema.items, \`\${location}.items\`, depth + 1);
  }

  if (schema.anyOf !== undefined) {
    if (!Array.isArray(schema.anyOf) || schema.anyOf.length === 0) {
      throw new TypeError(\`Invalid anyOf schema at \${location}\`);
    }
    schema.anyOf.forEach((child, i) =>
      assertSchema(child, \`\${location}.anyOf[\${i}]\`, depth + 1));
  }

  if (schema.enum !== undefined && !Array.isArray(schema.enum)) {
    throw new TypeError(\`Invalid enum schema at \${location}\`);
  }

  for (const key of ["minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"]) {
    if (schema[key] !== undefined &&
        (typeof schema[key] !== "number" || !Number.isFinite(schema[key]))) {
      throw new TypeError(\`Invalid \${key} schema at \${location}\`);
    }
  }

  for (const key of ["minItems", "maxItems", "minLength", "maxLength"]) {
    if (schema[key] !== undefined &&
        (!Number.isInteger(schema[key]) || schema[key] < 0)) {
      throw new TypeError(\`Invalid \${key} schema at \${location}\`);
    }
  }
}

function validateValue(schema, value, location, problems, depth = 0) {
  if (depth > 64) {
    problems.push(\`'\${location}' exceeds maximum validation depth\`);
    return;
  }

  if (schema.anyOf !== undefined) {
    const matched = schema.anyOf.some((branch) => {
      const branchProblems = [];
      validateValue(branch, value, location, branchProblems, depth + 1);
      return branchProblems.length === 0;
    });
    if (!matched) {
      problems.push(\`'\${location}' does not match any allowed schema\`);
      return;
    }
  }

  if (schema.type !== undefined) {
    const types = Array.isArray(schema.type) ? schema.type : [schema.type];
    if (!types.some((type) => schemaTypeMatches(value, type))) {
      problems.push(\`'\${location}' must match type \${types.join(" or ")}\`);
      return;
    }
  }

  if (schema.enum !== undefined && !schema.enum.some((item) =>
    Object.is(item, value) ||
    (item !== null && typeof item === "object" &&
     JSON.stringify(item) === JSON.stringify(value)))) {
    problems.push(\`'\${location}' is not an allowed enum value\`);
  }

  if (typeof value === "number" && Number.isFinite(value)) {
    if (schema.minimum !== undefined && value < schema.minimum)
      problems.push(\`'\${location}' must be at least \${schema.minimum}\`);
    if (schema.maximum !== undefined && value > schema.maximum)
      problems.push(\`'\${location}' must be at most \${schema.maximum}\`);
    if (schema.exclusiveMinimum !== undefined && value <= schema.exclusiveMinimum)
      problems.push(\`'\${location}' must be greater than \${schema.exclusiveMinimum}\`);
    if (schema.exclusiveMaximum !== undefined && value >= schema.exclusiveMaximum)
      problems.push(\`'\${location}' must be less than \${schema.exclusiveMaximum}\`);
  }

  if (typeof value === "string") {
    const length = [...value].length;
    if (schema.minLength !== undefined && length < schema.minLength)
      problems.push(\`'\${location}' is shorter than minLength\`);
    if (schema.maxLength !== undefined && length > schema.maxLength)
      problems.push(\`'\${location}' exceeds maxLength\`);
  }

  if (Array.isArray(value)) {
    if (schema.minItems !== undefined && value.length < schema.minItems)
      problems.push(\`'\${location}' has fewer than minItems\`);
    if (schema.maxItems !== undefined && value.length > schema.maxItems)
      problems.push(\`'\${location}' exceeds maxItems\`);
    if (schema.items !== undefined) {
      value.forEach((item, i) =>
        validateValue(schema.items, item, \`\${location}[\${i}]\`, problems, depth + 1));
    }
  }

  if (isObject(value)) {
    const properties = schema.properties ?? {};
    for (const name of schema.required ?? []) {
      if (!Object.prototype.hasOwnProperty.call(value, name))
        problems.push(\`'\${location}.\${name}' is required\`);
    }

    for (const [name, childValue] of Object.entries(value)) {
      if (Object.prototype.hasOwnProperty.call(properties, name)) {
        validateValue(properties[name], childValue, \`\${location}.\${name}\`, problems, depth + 1);
      } else if (schema.additionalProperties === false) {
        problems.push(\`unknown argument '\${location}.\${name}'\`);
      } else if (isSchemaObject(schema.additionalProperties)) {
        validateValue(schema.additionalProperties, childValue, \`\${location}.\${name}\`, problems, depth + 1);
      }
    }
  }
}

export function checkArguments(schema, args) {
  if (!isObject(args)) return ["arguments must be an object"];
  const problems = [];
  try {
    assertSchema(schema);
  } catch (error) {
    return [error.message];
  }
  validateValue(schema, args, "$", problems);
  return problems;
}`;

const testSource = String.raw`import test from "node:test";
import assert from "node:assert/strict";
import { checkArguments, createServer, ErrorCode, PROTOCOL_VERSIONS } from "../src/mcp/protocol.js";

const rootSchema = { type: "object", properties: {}, additionalProperties: false };

test("nested objects and additionalProperties schema are validated recursively", () => {
  const schema = {
    ...rootSchema,
    properties: {
      nested: {
        type: "object",
        properties: { name: { type: "string" } },
        required: ["name"],
        additionalProperties: false,
      },
      labels: {
        type: "object",
        additionalProperties: { type: "string" },
      },
    },
  };
  assert.ok(checkArguments(schema, { nested: {} }).length > 0);
  assert.ok(checkArguments(schema, { nested: { name: "x", extra: 1 } }).length > 0);
  assert.ok(checkArguments(schema, { labels: { a: 2 } }).length > 0);
  assert.deepEqual(checkArguments(schema, {
    nested: { name: "Rigby" }, labels: { a: "b" },
  }), []);
});

test("array items and minItems/maxItems are enforced", () => {
  const schema = {
    ...rootSchema,
    properties: {
      selection: {
        type: "array", minItems: 1, maxItems: 2,
        items: { type: "string" },
      },
    },
  };
  assert.ok(checkArguments(schema, { selection: [] }).length > 0);
  assert.ok(checkArguments(schema, { selection: ["ok", 4] }).length > 0);
  assert.ok(checkArguments(schema, { selection: ["a", "b", "c"] }).length > 0);
  assert.deepEqual(checkArguments(schema, { selection: ["bone"] }), []);
});

test("union types support nullable values", () => {
  const schema = { ...rootSchema, properties: { side: { type: ["string", "null"] } } };
  assert.deepEqual(checkArguments(schema, { side: null }), []);
  assert.deepEqual(checkArguments(schema, { side: "left" }), []);
  assert.ok(checkArguments(schema, { side: 42 }).length > 0);
});

test("anyOf and numeric exclusive bounds are enforced", () => {
  const schema = {
    ...rootSchema,
    properties: {
      curve: { anyOf: [
        { type: "string", enum: ["linear", "stepped"] },
        { type: "array", minItems: 4, maxItems: 4, items: { type: "number" } },
      ] },
      amount: { type: "number", exclusiveMinimum: 0, maximum: 10 },
    },
  };
  assert.deepEqual(checkArguments(schema, { curve: "linear", amount: 1 }), []);
  assert.deepEqual(checkArguments(schema, { curve: [0, 0.2, 0.8, 1], amount: 1 }), []);
  assert.ok(checkArguments(schema, { curve: [0, "bad"], amount: 0 }).length > 0);
});

test("string length limits are enforced", () => {
  const schema = {
    ...rootSchema,
    properties: { name: { type: "string", minLength: 2, maxLength: 4 } },
  };
  assert.ok(checkArguments(schema, { name: "x" }).length > 0);
  assert.ok(checkArguments(schema, { name: "longer" }).length > 0);
  assert.deepEqual(checkArguments(schema, { name: "bone" }), []);
});

test("duplicate tool names are rejected", () => {
  const tool = { name: "inspect", inputSchema: rootSchema, handler: async () => ({}) };
  assert.throws(() => createServer({
    name: "test", version: "1", tools: [tool, { ...tool }],
  }), /duplicate tool name/i);
});

test("invalid registered schema is rejected at startup", () => {
  const tool = {
    name: "invalid",
    inputSchema: { type: "object", properties: { x: { type: "invalid-type" } } },
    handler: async () => ({}),
  };
  assert.throws(() => createServer({
    name: "test", version: "1", tools: [tool],
  }), /invalid tool schema/i);
});

test("unsupported protocol version fails closed", async () => {
  const server = createServer({ name: "test", version: "1", tools: [] });
  const response = await server.handle({
    jsonrpc: "2.0", id: 1, method: "initialize",
    params: { protocolVersion: "unsupported" },
  });
  assert.equal(response.error.code, ErrorCode.INVALID_PARAMS);
  assert.equal(server.protocolVersion, null);

  const list = await server.handle({ jsonrpc: "2.0", id: 2, method: "tools/list" });
  assert.equal(list.error.code, ErrorCode.INVALID_REQUEST);
});

test("supported protocol version still initializes", async () => {
  const server = createServer({ name: "test", version: "1", tools: [] });
  const version = PROTOCOL_VERSIONS[0];
  const response = await server.handle({
    jsonrpc: "2.0", id: 3, method: "initialize",
    params: { protocolVersion: version },
  });
  assert.equal(response.result.protocolVersion, version);
  assert.equal(server.protocolVersion, version);
});
`;

try {
  original = await fs.readFile(sourcePath, "utf8");
  log("BASELINE_PROTOCOL_SHA256", hash(original));
  if (hash(original) !== expectedHash) throw new Error("Baseline hash mismatch.");

  try {
    await fs.access(testPath);
    throw new Error("Test file already exists; refusing to overwrite.");
  } catch (e) {
    if (e.code !== "ENOENT") throw e;
  }

  const startToken = "export function checkArguments(schema, args) {";
  const start = original.indexOf(startToken);
  const end = original.indexOf("\n}\n", start);
  if (start < 0 || end < 0 ||
      original.indexOf(startToken, start + startToken.length) >= 0) {
    throw new Error("checkArguments function boundary is missing or ambiguous.");
  }

  const oldFunction = original.slice(start, end + 2);
  const oldMap = "  const byName = new Map(tools.map((t) => [t.name, t]));";
  const oldVersion =
    "        const requested = params?.protocolVersion;\n" +
    "        negotiated = PROTOCOL_VERSIONS.includes(requested) ? requested : PROTOCOL_VERSIONS[0];";
  const oldList = "      case 'tools/list': {\n        return ok(id, {";
  const oldCall = "      case 'tools/call': {\n        if (!isObject(params)";

  for (const [name, token] of [
    ["tool map", oldMap],
    ["protocol negotiation", oldVersion],
    ["tools/list", oldList],
    ["tools/call", oldCall],
  ]) {
    if (original.split(token).length - 1 !== 1) throw new Error(`${name} anchor is not unique.`);
  }

  let updated = original.replace(oldFunction, replacement);

  updated = updated.replace(oldMap, String.raw`  if (!Array.isArray(tools)) {
    throw new TypeError("tools must be an array");
  }
  const names = new Set();
  for (const tool of tools) {
    if (!tool || typeof tool.name !== "string" || !tool.name.trim()) {
      throw new TypeError("Invalid tool definition: missing tool name");
    }
    if (names.has(tool.name)) throw new TypeError(\`Duplicate tool name: \${tool.name}\`);
    names.add(tool.name);
    if (!isSchemaObject(tool.inputSchema) || tool.inputSchema.type !== "object") {
      throw new TypeError(\`Invalid tool schema for '\${tool.name}': root must be an object\`);
    }
    try {
      assertSchema(tool.inputSchema, \`tool:\${tool.name}\`);
    } catch (error) {
      throw new TypeError(\`Invalid tool schema for '\${tool.name}': \${error.message}\`);
    }
  }
  const byName = new Map(tools.map((t) => [t.name, t]));`);

  updated = updated.replace(oldVersion, String.raw`        const requested = params?.protocolVersion;
        if (!PROTOCOL_VERSIONS.includes(requested)) {
          return fail(id, ErrorCode.INVALID_PARAMS,
            \`unsupported protocol version '\${requested ?? ""}'\`);
        }
        negotiated = requested;`);

  updated = updated.replace(oldList, String.raw`      case 'tools/list': {
        if (!negotiated) {
          return fail(id, ErrorCode.INVALID_REQUEST, "server has not been initialized");
        }
        return ok(id, {`);

  updated = updated.replace(oldCall, String.raw`      case 'tools/call': {
        if (!negotiated) {
          return fail(id, ErrorCode.INVALID_REQUEST, "server has not been initialized");
        }
        if (!isObject(params)`);

  if (updated === original) throw new Error("Patch produced no changes.");

  const backupRoot = path.join(root, "backups");
  await fs.mkdir(backupRoot, { recursive: true });
  backup = path.join(backupRoot, `v42a-protocol-fix-${Date.now()}`);
  await fs.mkdir(backup);
  await fs.copyFile(sourcePath, path.join(backup, "protocol.js"));
  log("BACKUP_DIR", backup);

  await fs.writeFile(sourcePath, updated, "utf8");
  changed = true;
  await fs.writeFile(testPath, testSource, "utf8");
  testCreated = true;

  log("PATCHED_PROTOCOL_SHA256", hash(updated));
  log("TEST_SHA256", hash(testSource));

  const targeted = spawnSync(process.execPath, ["--test", testPath], {
    cwd: root, encoding: "utf8",
  });
  log("TARGETED_EXIT", targeted.status);
  lines.push("TARGETED_OUTPUT_BEGIN", targeted.stdout ?? "", targeted.stderr ?? "", "TARGETED_OUTPUT_END");
  if (targeted.status !== 0) throw new Error("Targeted tests failed.");

  const full = spawnSync(
    process.platform === "win32" ? "npm.cmd" : "npm",
    ["test"],
    { cwd: root, encoding: "utf8", shell: process.platform === "win32" },
  );
  log("FULL_SUITE_EXIT", full.status);
  lines.push("FULL_SUITE_OUTPUT_BEGIN", full.stdout ?? "", full.stderr ?? "", "FULL_SUITE_OUTPUT_END");
  if (full.status !== 0) throw new Error("Full test suite failed.");

  const diff = spawnSync("git", ["diff", "--check", "--", "src/mcp/protocol.js"], {
    cwd: root, encoding: "utf8",
  });
  log("DIFF_CHECK_EXIT", diff.status);
  lines.push("DIFF_CHECK_OUTPUT_BEGIN", diff.stdout ?? "", diff.stderr ?? "", "DIFF_CHECK_OUTPUT_END");
  if (diff.status !== 0) throw new Error("git diff --check failed.");

  log("FINAL_PROTOCOL_SHA256", hash(await fs.readFile(sourcePath)));
  log("FINAL_TEST_SHA256", hash(await fs.readFile(testPath)));
  log("PATCH_RESULT", "PASS");
  log("AUTO_ROLLBACK", "NO");
  log("GIT_INDEX", "NOT_TOUCHED");
} catch (error) {
  log("ERROR", error?.stack ?? String(error));
  if (changed && original !== null) {
    await fs.writeFile(sourcePath, original, "utf8");
    if (testCreated) await fs.rm(testPath, { force: true });
    log("AUTO_ROLLBACK", "YES");
    log("RESTORED_PROTOCOL_SHA256", hash(await fs.readFile(sourcePath)));
  } else {
    log("AUTO_ROLLBACK", "NOT_REQUIRED");
  }
  log("PATCH_RESULT", "FAIL");
} finally {
  await fs.writeFile(reportPath, lines.join("\n"), "utf8");
  process.stdout.write(lines.join("\n") + "\n");
  process.stdout.write(`REPORT_FILE=${reportPath}\n`);
}
