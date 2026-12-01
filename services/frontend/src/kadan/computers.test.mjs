import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

function loadTs(filename, mocks) {
  const source = ts.transpileModule(
    readFileSync(new URL(filename, import.meta.url), "utf8"),
    { compilerOptions: { module: ts.ModuleKind.CommonJS } },
  ).outputText;
  const exports = {};
  runInNewContext(source, {
    exports,
    require: name => {
      assert.ok(name in mocks, `Unexpected require(${name}) in ${filename}`);
      return mocks[name];
    },
  });
  return exports;
}

const work = loadTs("./work.ts", { "./api": { api: async () => null } });
const { folderBasename, folderCrumbs, codingToolsSummary } = loadTs("./computers.ts", { "./work": work });

test("folderBasename returns the last folder name on Linux and Windows", () => {
  assert.equal(folderBasename("/home/ai/Kadan/"), "Kadan");
  assert.equal(folderBasename("C:\\Code\\Kadan"), "Kadan");
  assert.equal(folderBasename("C:\\"), "C:");
  assert.equal(folderBasename(" /home/me/Kadan Data/ "), "Kadan Data");
  assert.equal(folderBasename("/"), "/");
});

test("folderCrumbs splits Linux, Windows, and network locations into openable folders", () => {
  assert.deepEqual(JSON.parse(JSON.stringify(folderCrumbs("/home/ai/Kadan"))), [
    { name: null, path: "/" },
    { name: "home", path: "/home" },
    { name: "ai", path: "/home/ai" },
    { name: "Kadan", path: "/home/ai/Kadan" },
  ]);
  assert.deepEqual(JSON.parse(JSON.stringify(folderCrumbs("C:\\Users\\Andrew\\"))), [
    { name: "C:", path: "C:\\" },
    { name: "Users", path: "C:\\Users" },
    { name: "Andrew", path: "C:\\Users\\Andrew" },
  ]);
  assert.deepEqual(JSON.parse(JSON.stringify(folderCrumbs("D:\\"))), [{ name: "D:", path: "D:\\" }]);
  assert.deepEqual(JSON.parse(JSON.stringify(folderCrumbs("\\\\nas\\share\\docs"))), [
    { name: "share", path: "\\\\nas\\share\\" },
    { name: "docs", path: "\\\\nas\\share\\docs" },
  ]);
  assert.deepEqual(JSON.parse(JSON.stringify(folderCrumbs("/"))), [{ name: null, path: "/" }]);
  assert.equal(folderCrumbs("").length, 0);
});

test("codingToolsSummary counts ready coding tools", () => {
  const ready = { id: "codex", installed: true, auth: { status: "ready", login_method: "device_code" } };
  const missing = { id: "claude", installed: false, auth: { status: "unavailable", login_method: "oauth_code" } };
  assert.equal(codingToolsSummary([]), "No coding tools ready");
  assert.equal(codingToolsSummary([missing]), "No coding tools ready");
  assert.equal(codingToolsSummary([ready, missing]), "1 coding tool ready");
  assert.equal(codingToolsSummary([ready, { ...ready, id: "grok" }]), "2 coding tools ready");
});
