import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const source = ts.transpileModule(
  readFileSync(new URL("./sidebarLabels.ts", import.meta.url), "utf8"),
  { compilerOptions: { module: ts.ModuleKind.CommonJS } },
).outputText;
const labels = {};
runInNewContext(source, { exports: labels });

test("aroundLabel says around instead of a tilde", () => {
  assert.equal(labels.aroundLabel("Today 9:00 AM"), "Today around 9:00 AM");
  assert.equal(labels.aroundLabel("Tomorrow 7:30 PM"), "Tomorrow around 7:30 PM");
  assert.equal(labels.aroundLabel("Mon, Dec 7 · 9:00 AM"), "Mon, Dec 7 · around 9:00 AM");
  assert.equal(labels.aroundLabel("In 12 min"), "In about 12 min");
  assert.equal(labels.aroundLabel("Any moment"), "Any moment");
  assert.equal(labels.aroundLabel("Due soon"), "Due soon");
  assert.equal(labels.aroundLabel(""), "");
});

test("backInLabel shows how long a task stays in Later", () => {
  assert.equal(labels.backInLabel("2h"), "Back in 2 hours");
  assert.equal(labels.backInLabel("1h"), "Back in 1 hour");
  assert.equal(labels.backInLabel("5m"), "Back in 5 minutes");
  assert.equal(labels.backInLabel("3d"), "Back in 3 days");
  assert.equal(labels.backInLabel(null), "Back soon");
});

test("failedRunsLabel counts failed routine runs", () => {
  assert.equal(labels.failedRunsLabel(1), "1 routine run failed");
  assert.equal(labels.failedRunsLabel(3), "3 routine runs failed");
});
