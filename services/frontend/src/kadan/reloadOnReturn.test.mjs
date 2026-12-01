import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const source = ts.transpileModule(
  readFileSync(new URL("./reloadOnReturn.ts", import.meta.url), "utf8"),
  { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } },
).outputText;

function load(globals = {}) {
  const effects = [];
  const exports = {};
  const react = {
    useRef: (current) => ({ current }),
    useEffect: (effect) => { effects.push(effect); },
  };
  runInNewContext(source, { exports, require: () => react, Promise, ...globals });
  return { ...exports, effects };
}

function target() {
  const listeners = new Map();
  return {
    listeners,
    visibilityState: "visible",
    addEventListener(type, listener) { listeners.set(type, listener); },
    removeEventListener(type, listener) { if (listeners.get(type) === listener) listeners.delete(type); },
    fire(type) { listeners.get(type)?.(); },
  };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));

test("a burst of focus events starts one reload, and the next return after the gap reloads again", async () => {
  const { returnReloader } = load();
  let clock = 1_000;
  let runs = 0;
  const reload = returnReloader(async () => { runs += 1; }, 5000, () => clock);
  assert.equal(reload(), true);
  await settle();
  assert.equal(reload(), false);
  clock += 4_999;
  assert.equal(reload(), false);
  clock += 1;
  assert.equal(reload(), true);
  await settle();
  assert.equal(runs, 2);
});

test("no reload starts while one is still running, even after the gap", async () => {
  const { returnReloader } = load();
  let clock = 0;
  let finish;
  let runs = 0;
  const reload = returnReloader(() => { runs += 1; return new Promise((resolve) => { finish = resolve; }); }, 5000, () => clock);
  assert.equal(reload(), true);
  await settle();
  clock += 60_000;
  assert.equal(reload(), false);
  finish();
  await settle();
  assert.equal(reload(), true);
  await settle();
  assert.equal(runs, 2);
});

test("a failed reload is swallowed and does not block the next return", async () => {
  const { returnReloader } = load();
  let clock = 0;
  let runs = 0;
  const reload = returnReloader(async () => { runs += 1; throw new Error("offline"); }, 5000, () => clock);
  assert.equal(reload(), true);
  await settle();
  clock += 5000;
  assert.equal(reload(), true);
  await settle();
  assert.equal(runs, 2);
});

test("focus and the page becoming visible both count as a return; a hidden page does not", () => {
  const window = target();
  const document = target();
  const { watchReturns } = load({ window, document });
  let returns = 0;
  const stop = watchReturns(() => { returns += 1; });
  window.fire("focus");
  document.fire("visibilitychange");
  document.visibilityState = "hidden";
  document.fire("visibilitychange");
  assert.equal(returns, 2);
  stop();
  assert.equal(window.listeners.size, 0);
  assert.equal(document.listeners.size, 0);
});

test("without a window or document nothing is watched and stopping is safe", () => {
  const { watchReturns } = load();
  const stop = watchReturns(() => assert.fail("must not run"));
  stop();
});

test("the hook reloads once per return and removes its listeners on unmount", async () => {
  const window = target();
  const document = target();
  const { useReloadOnReturn, effects } = load({ window, document });
  const calls = [];
  useReloadOnReturn(async () => { calls.push("first"); });
  effects[0]();
  const unmount = effects[1]();
  window.fire("focus");
  document.fire("visibilitychange");
  await settle();
  assert.deepEqual(calls, ["first"]);
  unmount();
  assert.equal(window.listeners.size, 0);
  assert.equal(document.listeners.size, 0);
});
