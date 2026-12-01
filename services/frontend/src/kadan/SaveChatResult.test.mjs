import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";
import * as chatActions from "./chatActions.ts";
import * as problem from "./problem.ts";

const source = ts.transpileModule(readFileSync(new URL("./SaveChatResult.tsx", import.meta.url), "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
}).outputText;

function reply({ disabled = false, onOpenSpace = () => {} } = {}) {
  const slots = [], calls = [], pending = [];
  let cursor = 0, tree;
  const jsx = (type, props) => ({ type, props });
  const exports = {};
  const modules = {
    react: {
      useState(initial) {
        const index = cursor++;
        if (!(index in slots)) slots[index] = typeof initial === "function" ? initial() : initial;
        return [slots[index], value => { slots[index] = value; }];
      },
      useRef(value) { const index = cursor++; return slots[index] ??= { current: value }; },
    },
    "react/jsx-runtime": { jsx, jsxs: jsx },
    "./ActionMenu": { default: "ActionMenu" },
    "./ProblemMessage": { default: "ProblemMessage" },
    "./chatActions": chatActions,
    "./problem": problem,
    "./api": {
      agentPath: key => `/agents/${key}`,
      api(path, body, method = "POST") {
        calls.push({ path, body, method });
        return new Promise((resolve, reject) => pending.push({ resolve, reject }));
      },
    },
  };
  runInNewContext(source, { exports, require: name => modules[name], Date });
  function render() {
    cursor = 0;
    tree = exports.default({ agentKey: "guide", conversationId: "chat", disabled, onOpenSpace,
      message: { id: "reply", role: "assistant", content: "# Useful result\nDetails" },
    });
    return tree;
  }
  const all = (node = tree) => !node || typeof node !== "object" ? []
    : [node, ...[node.props?.children, node.props?.actions].flat(Infinity).flatMap(child => all(child ?? null))];
  render();
  return {
    calls, render,
    all: () => all(),
    menu: () => all().find(node => node.type === "ActionMenu"),
    button: label => all().find(node => node.type === "button" && [node.props.children].flat().includes(label)),
    status: () => all().find(node => node.props?.role === "status"),
    problem: () => all().find(node => node.type === "ProblemMessage").props.error,
    save() { return this.menu().props.items.find(item => item.label === "Save to Space").onSelect(); },
    settle: async (value, fail) => {
      const next = pending.shift();
      if (fail) next.reject(value); else next.resolve(value);
      await new Promise(resolve => setImmediate(resolve));
      render();
    },
  };
}

const now = () => new Date().toISOString();

test("replies get a labelled menu whose Save to Space works in one click with an automatic title", async () => {
  const view = reply();
  assert.equal(view.menu().props.label, "Reply options");
  assert.deepEqual(Array.from(view.menu().props.items, item => item.label), ["Save to Space"]);
  view.save();
  view.render();
  assert.equal(view.status().props.children, "Saving…");
  assert.equal(view.calls[0].path, "/agents/guide/conversations/chat/messages/reply/document");
  assert.equal(view.calls[0].body.title, "Useful result");
  await view.settle({ id: "page", title: "Useful result", created_at: now() });
  assert.equal(view.status().props.children[0], "Saved to Space");
  assert.ok(view.button("Open"));
  assert.ok(view.button("Undo"));
  assert.equal(view.menu(), undefined);
});

test("Open goes to the saved page in Space", async () => {
  const opened = [];
  const view = reply({ onOpenSpace: (id) => opened.push(id) });
  view.save();
  await view.settle({ id: "page", created_at: now() });
  view.button("Open").props.onClick();
  assert.deepEqual(opened, ["page"]);
});

test("Undo moves the new page to Trash, and saving again restores it", async () => {
  const view = reply();
  view.save();
  await view.settle({ id: "page", created_at: now() });
  view.button("Undo").props.onClick();
  assert.deepEqual(view.calls[1], { path: "/agents/guide/space/items/page", body: undefined, method: "DELETE" });
  await view.settle(undefined);
  assert.ok(view.menu());
  view.save();
  assert.equal(view.calls[2].path, "/agents/guide/space/items/page/restore");
  assert.equal(view.calls[2].method, "POST");
  await view.settle({ id: "page" });
  assert.equal(view.calls[3].path, "/agents/guide/conversations/chat/messages/reply/document");
  await view.settle({ id: "page", created_at: "2020-01-01T00:00:00Z" });
  assert.equal(view.status().props.children[0], "Saved to Space");
  assert.ok(view.button("Undo"));
});

test("a reply saved earlier says Already in Space and offers no Undo", async () => {
  const view = reply();
  view.save();
  await view.settle({ id: "page", created_at: "2020-01-01T00:00:00Z" });
  assert.equal(view.status().props.children[0], "Already saved to Space");
  assert.ok(view.button("Open"));
  assert.equal(view.button("Undo"), undefined);
});

test("rapid clicks cannot start two saves", async () => {
  const view = reply();
  view.save();
  view.save();
  assert.equal(view.calls.length, 1);
  await view.settle({ id: "page", created_at: now() });
});

test("a failed save shows a plain problem whose Try again repeats the same save", async () => {
  const view = reply();
  view.save();
  await view.settle(Object.assign(new Error("Storage unavailable"), { status: 503 }), true);
  const shown = view.problem();
  assert.ok(problem.isRetryable(shown));
  assert.equal(problem.describeProblem(shown).message, "Can't save this reply to Space.");
  shown.retry();
  assert.equal(view.calls[1].path, view.calls[0].path);
  await view.settle({ id: "page", created_at: now() });
  assert.equal(view.status().props.children[0], "Saved to Space");
});

test("a reply whose page is in Trash says so and points to Space", async () => {
  const view = reply();
  view.save();
  await view.settle(Object.assign(new Error("This result is in trash."), { status: 409 }), true);
  assert.equal(problem.describeProblem(view.problem()).message, "This reply's page is in Space's Trash.");
  assert.ok(view.button("Open Space"));
});

test("nothing is saved while chat storage is unavailable", () => {
  const view = reply({ disabled: true });
  assert.equal(view.menu().props.items[0].disabled, true);
  view.save();
  assert.equal(view.calls.length, 0);
});

test("automatic titles come from the reply's first line", () => {
  assert.equal(chatActions.replyTitle("## Plan for Monday\nMore"), "Plan for Monday");
  assert.equal(chatActions.replyTitle("   \n"), "Saved reply");
  assert.equal(chatActions.replyTitle("x".repeat(300)).length, 100);
});
