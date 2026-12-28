import fs from "node:fs/promises";
import path from "node:path";
import crypto from "node:crypto";
import { spawnSync } from "node:child_process";

const root = process.argv[2];
const reportPath = process.argv[3];
const protocolPath = path.join(root, "src/mcp/protocol.js");
const testPath = path.join(root, "tests/mcpsecurity.test.js");

const expectedProtocolHash =
  "370141ffcfddebc9d318c103ecea4d5e1e5e839a16857a3e9dbe76563ff160bf";

const sha256 = (value) =>
  crypto.createHash("sha256").update(value).digest("hex");

const report = [];
const log = (key, value) => report.push(`${key}=${value}`);

let originalProtocol = null;
let backupDir = null;
let patched = false;
let testCreated = false;

const testSource = String.raw`import test from "node:test";
import assert from "node:assert/strict";
import {
  checkArguments,
  createServer,
  ErrorCode,
  PROTOCOL_VERSIONS,
} from "../src/mcp/protocol.js";

const baseSchema = {
  type: "object",
  properties: {},
  additionalProperties: false,
};

test("nested object required and additionalProperties are enforced", () => {
  const schema = {
    ...baseSchema,
    properties: {
      settings: {
        type: "object",
        properties: {
          name: { type: "string" },
        },
        required: ["name"],
        additionalProperties: false,
      },
    },
  };

  assert.ok(checkArguments(schema, {
    settings: {},
  }).some((x) => x.includes("settings.name")));

  assert.ok(checkArguments(schema, {
    settings: { name: "Rigby", injected: true },
  }).some((x) => x.includes("settings.injected")));

  assert.deepEqual(checkArguments(schema, {
    settings: { name: "Rigby" },
  }), []);
});

test("array item schemas and item counts are enforced", () => {
  const schema = {
    ...baseSchema,
    properties: {
      selection: {
        type: "array",
        minItems: 1,
        maxItems: 2,
        items: { type: "string" },
      },
    },
  };

  assert.ok(checkArguments(schema, {
    selection: [],
  }).some((x) => x.includes("minItems")));

  assert.ok(checkArguments(schema, {
    selection: ["ok", 7],
  }).some((x) => x.includes("selection[1]")));

  assert.ok(checkArguments(schema, {
    selection: ["a", "b", "c"],
  }).some((x) => x.includes("maxItems")));

  assert.deepEqual(checkArguments(schema, {
    selection: ["bone_a"],
  }), []);
});

test("union types accept string or null and reject other values", () => {
  const schema = {
    ...baseSchema,
    properties: {
      side: { type: ["string", "null"] },
    },
  };

  assert.deepEqual(checkArguments(schema, { side: null }), []);
  assert.deepEqual(checkArguments(schema, { side: "left" }), []);
  assert.ok(checkArguments(schema, { side: 42 }).length > 0);
});

test("anyOf validates at least one branch", () => {
  const schema = {
    ...baseSchema,
    properties: {
      curve: {
        anyOf: [
          {
            type: "string",
            enum: ["linear", "stepped"],
          },
          {
            type: "array",
            minItems: 4,
            maxItems: 4,
            items: { type: "number" },
          },
        ],
      },
    },
  };

  assert.deepEqual(checkArguments(schema, { curve: "linear" }), []);
  assert.deepEqual(checkArguments(schema, { curve: [0, 0.2, 0.8, 1] }), []);
  assert.ok(checkArguments(schema, { curve: [0, "bad"] }).length > 0);
});

test("exclusiveMinimum and numeric boundaries are enforced", () => {
  const schema = {
    ...baseSchema,
    properties: {
      amount: {
        type: "number",
        exclusiveMinimum: 0,
        maximum: 10,
      },
    },
  };

  assert.ok(checkArguments(schema, { amount: 0 }).length > 0);
  assert.ok(checkArguments(schema, { amount: 11 }).length > 0);
  assert.deepEqual(checkArguments(schema, { amount: 0.5 }), []);
});

test("string length constraints are enforced", () => {
  const schema = {
    ...baseSchema,
    properties: {
      name: {
        type: "string",
        minLength: 2,
        maxLength: 4,
      },
    },
  };

  assert.ok(checkArguments(schema, { name: "a" }).length > 0);
  assert.ok(checkArguments(schema, { name: "abcdef" }).length > 0);
  assert.deepEqual(checkArguments(schema, { name: "bone" }), []);
});

test("duplicate tool names fail server construction", () => {
  const tool = {
    name: "inspect",
    inputSchema: baseSchema,
    handler: async () => ({}),
  };

  assert.throws(
    () => createServer({
      name: "test",
      version: "1",
      tools: [tool, { ...tool }],
    }),
    /duplicate tool name/i,
  );
});

test("invalid tool schema fails server construction", () => {
  const tool = {
    name: "invalid",
    inputSchema: {
      type: "object",
      properties: {
        value: { type: "not-a-json-schema-type" },
      },
    },
    handler: async () => ({}),
  };

  assert.throws(
    () => createServer({
      name: "test",
      version: "1",
      tools: [tool],
    }),
    /invalid.*schema/i,
  );
});

test("unsupported protocol version fails without negotiation", async () => {
  const server = createServer({
    name: "test",
    version: "1",
    tools: [],
  });

  const response = await server.handle({
    jsonrpc: "2.0",
    id: 1,
    method: "initialize",
    params: { protocolVersion: "unsupported-version" },
  });

  assert.equal(response.error.code, ErrorCode.INVALID_PARAMS);
  assert.equal(server.protocolVersion, null);
});

test("supported protocol versions still initialize", async () => {
  const server = createServer({
    name: "test",
    version: "1",
    tools: [],
  });

  const version = PROTOCOL_VERSIONS[0];
  const response = await server.handle({
    jsonrpc: "2.0",
    id: 2,
    method: "initialize",
    params: { protocolVersion: version },
  });

  assert.equal(response.result.protocolVersion, version);
  assert.equal(server.protocolVersion, version);
});
`;

const replacementFunction = String.raw`const isSchemaObject = (value) =>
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
  if (depth > 64) {
    throw new TypeError(\`Invalid tool schema at \${location}: maximum schema depth exceeded\`);
  }
  if (!isSchemaObject(schema)) {
    throw new TypeError(\`Invalid tool schema at \${location}: expected an object\`);
  }

  if (schema.type !== undefined) {
    const types = Array.isArray(schema.type) ? schema.type : [schema.type];
    if (!types.length || types.some((type) => !JSON_SCHEMA_TYPES.has(type))) {
      throw new TypeError(\`Invalid tool schema at \${location}: unsupported type\`);
    }
  }

  if (schema.properties !== undefined) {
    if (!isSchemaObject(schema.properties)) {
      throw new TypeError(\`Invalid tool schema at \${location}.properties\`);
    }
    for (const [name, child] of Object.entries(schema.properties)) {
      assertSchema(child, \`\${location}.properties.\${name}\`, depth + 1);
    }
  }

  if (schema.required !== undefined &&
      (!Array.isArray(schema.required) ||
       schema.required.some((name) => typeof name !== "string"))) {
    throw new TypeError(\`Invalid tool schema at \${location}.required\`);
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
      throw new TypeError(\`Invalid tool schema at \${location}.anyOf\`);
    }
    schema.anyOf.forEach((child, index) =>
      assertSchema(child, \`\${location}.anyOf[\${index}]\`, depth + 1));
  }

  if (schema.enum !== undefined && !Array.isArray(schema.enum)) {
    throw new TypeError(\`Invalid tool schema at \${location}.enum\`);
  }

  for (const key of [
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
  ]) {
    if (schema[key] !== undefined &&
        (typeof schema[key] !== "number" || !Number.isFinite(schema[key]))) {
      throw new TypeError(\`Invalid tool schema at \${location}.\${key}\`);
    }
  }

  for (const key of ["minItems", "maxItems", "minLength", "maxLength"]) {
    if (schema[key] !== undefined &&
        (!Number.isInteger(schema[key]) || schema[key] < 0)) {
      throw new TypeError(\`Invalid tool schema at \${location}.\${key}\`);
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
    problems.push(\`'\${location}' must be one of the permitted enum values\`);
    return;
  }

  if (typeof value === "number" && Number.isFinite(value)) {
    if (schema.minimum !== undefined && value < schema.minimum) {
      problems.push(\`'\${location}' must be at least \${schema.minimum}\`);
    }
    if (schema.maximum !== undefined && value > schema.maximum) {
      problems.push(\`'\${location}' must be at most \${schema.maximum}\`);
    }
    if (schema.exclusiveMinimum !== undefined && value <= schema.exclusiveMinimum) {
      problems.push(\`'\${location}' must be greater than \${schema.exclusiveMinimum}\`);
    }
    if (schema.exclusiveMaximum !== undefined && value >= schema.exclusiveMaximum) {
      problems.push(\`'\${location}' must be less than \${schema.exclusiveMaximum}\`);
    }
  }

  if (typeof value === "string") {
    const length = [...value].length;
    if (schema.minLength !== undefined && length < schema.minLength) {
      problems.push(\`'\${location}' is shorter than minLength \${schema.minLength}\`);
    }
    if (schema.maxLength !== undefined && length > schema.maxLength) {
      problems.push(\`'\${location}' exceeds maxLength \${schema.maxLength}\`);
    }
  }

  if (Array.isArray(value)) {
    if (schema.minItems !== undefined && value.length < schema.minItems) {
      problems.push(\`'\${location}' has fewer than minItems \${schema.minItems}\`);
    }
    if (schema.maxItems !== undefined && value.length > schema.maxItems) {
      problems.push(\`'\${location}' exceeds maxItems \${schema.maxItems}\`);
    }
    if (schema.items !== undefined) {
      value.forEach((item, index) =>
        validateValue(schema.items, item, \`\${location}[\${index}]\`, problems, depth + 1));
    }
  }

  if (isObject(value)) {
    const properties = schema.properties ?? {};
    for (const name of schema.required ?? []) {
      if (!Object.prototype.hasOwnProperty.call(value, name)) {
        problems.push(\`'\${location}.\${name}' is required\`);
      }
    }

    for (const [name, childValue] of Object.entries(value)) {
      if (Object.prototype.hasOwnProperty.call(properties, name)) {
        validateValue(
          properties[name],
          childValue,
          \`\${location}.\${name}\`,
          problems,
          depth + 1,
        );
      } else if (schema.additionalProperties === false) {
        problems.push(\`unknown argument '\${location}.\${name}'\`);
      } else if (isSchemaObject(schema.additionalProperties)) {
        validateValue(
          schema.additionalProperties,
          childValue,
          \`\${location}.\${name}\`,
          problems,
          depth + 1,
        );
      }
    }
  }
}

/**
 * Recursively validates tool arguments against the supported JSON Schema keywords.
 * Returns an empty list when valid.
 */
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

try {
  const original = await fs.readFile(protocolPath, "utf8");
  originalProtocol = original;

  const actualHash = sha256(original);
  log("BASELINE_PROTOCOL_SHA256", actualHash);

  if (actualHash !== expectedProtocolHash) {
    throw new Error("protocol.js baseline hash mismatch; source not modified");
  }

  try {
    await fs.access(testPath);
    throw new Error("New test path already exists; refusing to overwrite");
  } catch (error) {
    if (error.code !== "ENOENT") throw error;
  }

  const startToken = "export function checkArguments(schema, args) {";
  const endToken = "\n}\n\n/**\n * Creates a server.";
  const start = original.indexOf(startToken);
  const end = original.indexOf(endToken, start);

  if (start < 0 || end < 0 ||
      original.indexOf(startToken, start + 1) >= 0) {
    throw new Error("checkArguments anchor missing or non-unique");
  }

  const oldFunction = original.slice(start, end + 2);
  const oldByName = "  const byName = new Map(tools.map((t) => [t.name, t]));";
  const oldNegotiation =
    "        const requested = params?.protocolVersion;\n" +
    "        negotiated = PROTOCOL_VERSIONS.includes(requested) ? requested : PROTOCOL_VERSIONS[0];";

  if (original.split(oldByName).length - 1 !== 1) {
    throw new Error("Tool map anchor is not unique");
  }
  if (original.split(oldNegotiation).length - 1 !== 1) {
    throw new Error("Protocol negotiation anchor is not unique");
  }

  let updated = original.replace(oldFunction, replacementFunction);

  const newByName = String.raw`  const names = new Set();
  for (const tool of tools) {
    if (!tool || typeof tool.name !== "string" || !tool.name.trim()) {
      throw new TypeError("Invalid tool definition: missing tool name");
    }
    if (names.has(tool.name)) {
      throw new TypeError(\`Duplicate tool name: \${tool.name}\`);
    }
    names.add(tool.name);
    if (!isSchemaObject(tool.inputSchema)) {
      throw new TypeError(\`Invalid tool schema for '\${tool.name}'\`);
    }
    assertSchema(tool.inputSchema, \`tool:\${tool.name}\`);
  }
  const byName = new Map(tools.map((t) => [t.name, t]));`;

  updated = updated.replace(oldByName, newByName);

  const newNegotiation = String.raw`        const requested = params?.protocolVersion;
        if (!PROTOCOL_VERSIONS.includes(requested)) {
          return fail(
            id,
            ErrorCode.INVALID_PARAMS,
            \`unsupported protocol version '\${requested ?? ""}'\`,
          );
        }
        negotiated = requested;`;

  updated = updated.replace(oldNegotiation, newNegotiation);

  if (updated === original) {
    throw new Error("Patch produced no changes");
  }

  const backupRoot = path.join(root, "backups");
  await fs.mkdir(backupRoot, { recursive: true });
  backupDir = path.join(backupRoot, `v42a-protocol-${new Date().toISOString().replace(/[-:.TZ]/g, "")}`);
  await fs.mkdir(backupDir, { recursive: false });
  await fs.copyFile(protocolPath, path.join(backupDir, "protocol.js"));

  log("BACKUP_DIR", backupDir);

  await fs.writeFile(protocolPath, updated, "utf8");
  await fs.writeFile(testPath, testSource, "utf8");
  patched = true;
  testCreated = true;

  log("PATCH_PROTOCOL_SHA256", sha256(updated));
  log("TEST_SHA256", sha256(testSource));

  const node = process.execPath;
  const targeted = spawnSync(node, ["--test", testPath], {
    cwd: root,
    encoding: "utf8",
  });

  log("TARGETED_EXIT", targeted.status);
  report.push("TARGETED_OUTPUT_BEGIN", targeted.stdout ?? "", targeted.stderr ?? "", "TARGETED_OUTPUT_END");

  if (targeted.status !== 0) {
    throw new Error("Targeted MCP security tests failed");
  }

  const npm = process.platform === "win32" ? "npm.cmd" : "npm";
  const full = spawnSync(npm, ["test"], {
    cwd: root,
    encoding: "utf8",
    shell: process.platform === "win32",
  });

  log("FULL_SUITE_EXIT", full.status);
  report.push("FULL_SUITE_OUTPUT_BEGIN", full.stdout ?? "", full.stderr ?? "", "FULL_SUITE_OUTPUT_END");

  if (full.status !== 0) {
    throw new Error("Full MCP Server test suite failed");
  }

  const diffCheck = spawnSync("git", [
    "diff", "--check", "--", "src/mcp/protocol.js",
  ], {
    cwd: root,
    encoding: "utf8",
  });

  log("DIFF_CHECK_EXIT", diffCheck.status);
  report.push("DIFF_CHECK_OUTPUT_BEGIN", diffCheck.stdout ?? "", diffCheck.stderr ?? "", "DIFF_CHECK_OUTPUT_END");

  if (diffCheck.status !== 0) {
    throw new Error("git diff --check failed for protocol.js");
  }

  log("FINAL_PROTOCOL_SHA256", sha256(await fs.readFile(protocolPath)));
  log("FINAL_TEST_SHA256", sha256(await fs.readFile(testPath)));
  log("PATCH_RESULT", "PASS");
  log("AUTO_ROLLBACK", "NO");
  log("GIT_INDEX", "NOT_TOUCHED");
} catch (error) {
  log("ERROR", error?.stack ?? String(error));

  if (patched && originalProtocol !== null) {
    await fs.writeFile(protocolPath, originalProtocol, "utf8");
    if (testCreated) {
      await fs.rm(testPath, { force: true });
    }
    log("AUTO_ROLLBACK", "YES");
    log("RESTORED_PROTOCOL_SHA256", sha256(await fs.readFile(protocolPath)));
  } else {
    log("AUTO_ROLLBACK", "NOT_REQUIRED");
  }

  log("PATCH_RESULT", "FAIL");
} finally {
  await fs.writeFile(reportPath, report.join("\n"), "utf8");
  process.stdout.write(report.join("\n") + "\n");
  process.stdout.write(`REPORT_FILE=${reportPath}\n`);
}
