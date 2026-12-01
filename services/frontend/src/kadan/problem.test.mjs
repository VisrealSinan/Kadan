import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";
import { ApiError } from "./api.ts";
import {
  describeProblem, hasProblem, PlainError, plainServiceText, retryable, isRetryable,
} from "./problem.ts";

test("service failures become the shared plain sentences with the original text under Details", () => {
  assert.deepEqual(describeProblem(new ApiError("Failed to fetch", 0, "network")),
    { message: "Can't connect to Kadan.", detail: "Failed to fetch" });
  assert.deepEqual(describeProblem(new ApiError("bad gateway", 502), { destination: "the other computer" }),
    { message: "Can't connect to the other computer.", detail: "bad gateway (error 502)" });
  assert.deepEqual(describeProblem(new ApiError("Authentication required", 401, "auth_required")),
    { message: "Sign in again.", detail: "Authentication required (error 401)" });
  assert.equal(describeProblem(new ApiError("Routine not found", 404), { item: "routine" }).message, "Can't find this routine.");
  assert.equal(describeProblem(new ApiError("missing", 404)).message, "Can't find this item.");
  assert.equal(describeProblem(new ApiError("Agent assignment changed", 409)).message,
    "This item changed somewhere else. Reload it, then try again.");
  for (const status of [423, 429, 503]) {
    assert.equal(describeProblem(new ApiError("queue full", status)).message, "Kadan is busy. Try again in a moment.");
  }
  assert.deepEqual(describeProblem(new ApiError("Traceback: KeyError 'x'", 500)),
    { message: "Something went wrong.", detail: "Traceback: KeyError 'x' (error 500)" });
  assert.equal(describeProblem(new ApiError("bad field", 422)).message, "Something went wrong.");
});

test("network and unexpected errors never reach the screen as raw text", () => {
  assert.deepEqual(describeProblem(new TypeError("Failed to fetch")),
    { message: "Can't connect to Kadan.", detail: "Failed to fetch" });
  assert.deepEqual(describeProblem(new TypeError("Cannot read properties of undefined (reading 'id')")),
    { message: "Something went wrong.", detail: "Cannot read properties of undefined (reading 'id')" });
  assert.deepEqual(describeProblem(new Error("tsuchi: database is locked")),
    { message: "Something went wrong.", detail: "tsuchi: database is locked" });
  assert.deepEqual(describeProblem(42), { message: "Something went wrong.", detail: "42" });
});

test("text the UI wrote is shown as written", () => {
  assert.deepEqual(describeProblem("Choose a folder first."), { message: "Choose a folder first." });
  assert.deepEqual(describeProblem(new PlainError("Attach up to 10 files per message.")),
    { message: "Attach up to 10 files per message." });
  assert.deepEqual(describeProblem({ message: "Can't connect to Tailscale.", detail: "tailscaled not running" }),
    { message: "Can't connect to Tailscale.", detail: "tailscaled not running" });
});

test("errors from another realm are still recognised", () => {
  const foreign = runInNewContext("({ api: Object.assign(new Error('boom'), { name: 'ApiError', status: 503 }), net: new TypeError('NetworkError when attempting to fetch resource.') })");
  assert.equal(describeProblem(foreign.api).message, "Kadan is busy. Try again in a moment.");
  assert.equal(describeProblem(foreign.net).message, "Can't connect to Kadan.");
});

test("retryable keeps the cause and the retry", () => {
  let ran = 0;
  const failure = retryable(new ApiError("down", 0), () => { ran++; });
  assert.equal(isRetryable(failure), true);
  assert.equal(isRetryable(new Error("x")), false);
  assert.equal(describeProblem(failure).message, "Can't connect to Kadan.");
  failure.retry();
  assert.equal(ran, 1);
});

test("service text under Details names Settings instead of the old Kadan Server pages", () => {
  assert.equal(plainServiceText("Download Chat & thinking in Kadan Server → AI models first."),
    "Download Chat & thinking in Settings › AI models first.");
  assert.equal(plainServiceText("Chat isn’t running on Kadan Server right now. Check AI models in Kadan Server."),
    "Chat isn’t running on Kadan right now. Check AI models in Settings.");
  assert.equal(plainServiceText("Worker crashed"), "Worker crashed");
});

test("hasProblem treats empty values as no problem", () => {
  for (const empty of [null, undefined, false, ""]) assert.equal(hasProblem(empty), false);
  assert.equal(hasProblem("x"), true);
  assert.equal(hasProblem(new Error("x")), true);
});

function renderProblem(props) {
  const source = ts.transpileModule(readFileSync(new URL("./ProblemMessage.tsx", import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const problemModule = { describeProblem, hasProblem, isRetryable, plainServiceText };
  const exports = {};
  const jsx = (type, props) => ({ type, props });
  runInNewContext(source, {
    exports,
    require: name => ({ "lucide-react": { X: "X" }, "./problem": problemModule, "react/jsx-runtime": { jsx, jsxs: jsx } })[name],
  });
  const expand = node => {
    if (!node || typeof node !== "object") return node;
    if (typeof node.type === "function") return expand(node.type(node.props));
    const children = node.props?.children;
    return { ...node, props: { ...node.props, children: Array.isArray(children) ? children.map(expand) : expand(children) } };
  };
  return expand(exports.default(props));
}

function nodes(node) {
  if (!node || typeof node !== "object") return [];
  return [node, ...[node.props?.children].flat(Infinity).flatMap(nodes)];
}

test("ProblemMessage shows the sentence, Try again, Details, and a close button", () => {
  let retried = 0, dismissed = 0;
  const tree = renderProblem({
    error: new ApiError("Internal Server Error", 500),
    onRetry: () => retried++,
    onDismiss: () => dismissed++,
  });
  assert.equal(tree.props.role, "alert");
  assert.equal(tree.props.className, "problem");
  const all = nodes(tree);
  assert.equal(all.find(node => node.props?.className === "problem-message").props.children, "Something went wrong.");
  const retry = all.find(node => node.props?.className === "problem-retry");
  assert.equal(retry.props.children, "Try again");
  retry.props.onClick();
  assert.equal(retried, 1);
  const close = all.find(node => node.props?.className === "icon problem-dismiss");
  assert.equal(close.props["aria-label"], "Close");
  close.props.onClick();
  assert.equal(dismissed, 1);
  const details = all.find(node => node.type === "details");
  assert.equal(details.props.className, "problem-details");
  assert.equal(nodes(details).find(node => node.type === "summary").props.children, "Details");
  assert.equal(nodes(details).find(node => node.type === "p").props.children, "Internal Server Error (error 500)");
});

test("ProblemMessage takes Try again from a retryable error and hides empty parts", () => {
  let retried = 0;
  const tree = renderProblem({ error: retryable(new ApiError("down", 0), () => retried++), className: "work-banner" });
  assert.equal(tree.props.className, "problem work-banner");
  nodes(tree).find(node => node.props?.className === "problem-retry").props.onClick();
  assert.equal(retried, 1);
  const plain = nodes(renderProblem({ error: "Choose a folder first." }));
  assert.equal(plain.some(node => node.type === "button"), false);
  assert.equal(plain.some(node => node.type === "details"), false);
  assert.equal(renderProblem({ error: "" }), null);
  assert.equal(renderProblem({ error: null }), null);
});

test("ProblemMessage disables Try again while retrying", () => {
  const tree = renderProblem({ error: new ApiError("down", 0), onRetry: () => {}, retrying: true });
  assert.equal(nodes(tree).find(node => node.props?.className === "problem-retry").props.disabled, true);
});

test("ProblemMessage shows extra actions next to Try again", () => {
  const extra = { type: "button", props: { children: "Server settings" } };
  const tree = renderProblem({ error: new ApiError("down", 0), actions: extra });
  assert.ok(nodes(tree).some(node => node.props?.children === "Server settings"));
});
