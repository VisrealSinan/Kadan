import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

function load(file, modules = {}) {
  const source = ts.transpileModule(readFileSync(new URL(file, import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const exports = {};
  runInNewContext(source, { exports, require: (name) => modules[name] ?? {} });
  return exports;
}

const settings = load("./runLocation.ts");
// Values made inside the sandbox carry its prototypes; compare them as plain data.
const plain = (value) => JSON.parse(JSON.stringify(value));
const saved = [{ id: "a", label: "Living room PC", host: "http://192.168.1.50:8000" }];

test("an address works with or without http://", () => {
  assert.equal(settings.normalizeAddress(" 192.168.1.50:8000/ "), "http://192.168.1.50:8000");
  assert.equal(settings.normalizeAddress("http://192.168.1.50:8000"), "http://192.168.1.50:8000");
  assert.equal(settings.normalizeAddress("https://kadan.example.ts.net//"), "https://kadan.example.ts.net");
  assert.equal(settings.normalizeAddress("   "), "");
});

test("saved computers match however the address was typed", () => {
  assert.equal(settings.findSaved(saved, "192.168.1.50:8000/")?.id, "a");
  assert.equal(settings.findSaved(saved, "192.168.1.51:8000"), undefined);
  assert.equal(settings.findSaved(saved, ""), undefined);
});

test("the sidebar names the other computer, never its address", () => {
  assert.equal(settings.runLocationLabel({ mode: "host", active_host: "http://192.168.1.50:8000", saved_servers: saved }), "This computer");
  assert.equal(settings.runLocationLabel({ mode: "connect", active_host: "192.168.1.50:8000", saved_servers: saved }), "Living room PC");
  assert.equal(settings.runLocationLabel({ mode: "connect", active_host: "http://10.0.0.2:8000", saved_servers: saved }), "Another computer");
  const unnamed = [{ id: "u", label: "10.0.0.2:8000", host: "http://10.0.0.2:8000" }];
  assert.equal(settings.runLocationLabel({ mode: "connect", active_host: "http://10.0.0.2:8000", saved_servers: unnamed }), "Another computer");
});

test("a new computer is remembered once, under its name or its address", () => {
  assert.equal(settings.rememberComputer(saved, "http://192.168.1.50:8000", "Other"), saved);
  assert.deepEqual(
    plain(settings.rememberComputer(saved, "http://10.0.0.2:8000", "  Office  ", "b").at(-1)),
    { id: "b", label: "Office", host: "http://10.0.0.2:8000" },
  );
  assert.equal(settings.rememberComputer([], "http://10.0.0.2:8000", "", "c")[0].label, "10.0.0.2:8000");
});

test("Connect checks the other computer before switching to it", async () => {
  const calls = [];
  const deps = (ok) => ({
    test: async (host) => { calls.push(["test", host]); return ok ? { ok: true, message: "" } : { ok: false, message: "timed out" }; },
    save: async (config) => { calls.push(["save", config]); return config; },
  });

  const failed = await settings.connectToComputer("10.0.0.2:8000", "Office", saved, deps(false));
  assert.equal(failed.ok, false);
  assert.equal(failed.problem.message, settings.CANT_REACH);
  assert.equal(failed.problem.detail, "timed out");
  assert.deepEqual(calls, [["test", "http://10.0.0.2:8000"]]);

  calls.length = 0;
  const done = await settings.connectToComputer("10.0.0.2:8000", "Office", saved, deps(true));
  assert.equal(done.ok, true);
  assert.equal(done.config.mode, "connect");
  assert.equal(done.config.active_host, "http://10.0.0.2:8000");
  assert.equal(done.config.saved_servers.at(-1).label, "Office");
  assert.deepEqual(calls.map(([kind]) => kind), ["test", "save"]);

  calls.length = 0;
  const empty = await settings.connectToComputer("  ", "", saved, deps(true));
  assert.deepEqual(plain(empty), { ok: false, problem: { message: settings.NEED_ADDRESS } });
  assert.deepEqual(calls, []);
});

test("version and timing appear only in the connection check summary", () => {
  assert.equal(settings.checkSummary({ ok: true, message: "", version: "1.4.0", latency_ms: 12 }), "Connection works · version 1.4.0 · 12 ms");
  assert.equal(settings.checkSummary({ ok: true, message: "" }), "Connection works");
});
