import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { researchCandidates } from "./research.mjs";

function request(method, args) {
  const params = { name: "search_x_with_grok", arguments: { query: "OpenAI", ...args } };
  const reply = spawnSync(process.execPath, [fileURLToPath(new URL("./server.mjs", import.meta.url))], {
    env: { GROK_CONSULT_CLI: "deliberately-relative" },
    input: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }) + "\n",
    timeout: 5000, encoding: "utf8",
  });
  assert.equal(reply.status, 0, reply.stderr);
  return JSON.parse(reply.stdout).result;
}

test("MCP rejects implicit X searches before checking for a Grok runtime", () => {
  const { tools } = request("tools/list");
  const schema = tools.find(tool => tool.name === "search_x_with_grok").inputSchema;
  assert.equal(schema.properties.user_requested_grok.default, false);
  assert.ok(schema.required.includes("user_requested_grok"));
  for (const user_requested_grok of [undefined, false, "true", 1, null]) {
    const reply = request("tools/call", { user_requested_grok, research_only: true });
    assert.equal(reply.isError, true);
    assert.match(reply.content[0].text, /off by default/);
  }
  assert.match(request("tools/call", {}).content[0].text, /off by default/);
});

test("Research requires explicit intent and refuses unrelated context or logged-in fallbacks", () => {
  const opts = { user_requested_grok: true, research_only: true };
  for (const extra of [{ context: "private" }, { criteria: "other" }, { allow_authenticated_fallback: true },
    { query: "https://x.com/writer/status/1780123456789012345" }]) {
    assert.match(request("tools/call", { ...opts, ...extra }).content[0].text, /public search terms/);
  }
  const missing = request("tools/call", opts);
  assert.equal(missing.isError, true);
  assert.match(missing.content[0].text, /absolute path/);
});

test("Only URLs from completed native searches inside the requested window reach Research", () => {
  const url = "https://x.com/writer/status/1780123456789012345";
  const proof = { verified: true, x_search_completed_call_count: 1, session_id: "private" };
  const window = { matched: [{ url, title: "untrusted" }], excluded_outside_window: [{ url: "old" }] };
  const result = researchCandidates("OpenAI", proof, window, false);
  assert.deepEqual(result.structuredContent, {
    source: "grok", platform: "x", mode: "content", query: "OpenAI", results: [{ url }],
  });
  assert.deepEqual(JSON.parse(result.content[0].text), result.structuredContent);
  assert.throws(() => researchCandidates("OpenAI", proof, window, true), /Incomplete/);
  assert.throws(() => researchCandidates("OpenAI", { verified: true }, window, false), /Incomplete/);
  assert.deepEqual(researchCandidates("OpenAI", proof, { matched: [] }, false).structuredContent.results, []);
});
