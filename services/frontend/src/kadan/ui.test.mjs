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
  runInNewContext(source, { exports, require: name => { assert.ok(name in modules, name); return modules[name]; } });
  return exports;
}

const jsx = (type, props) => ({ type, props });
const ui = load("./ui.tsx", {
  "react/jsx-runtime": { jsx, jsxs: jsx },
  "lucide-react": { X: "X" },
  "./confirmLabels": load("./confirmLabels.ts"),
});

function elements(node) {
  if (!node || typeof node !== "object") return [];
  return [node, ...[node.props?.children].flat(Infinity).flatMap(child => elements(child ?? null))];
}

test("Notice defaults to the calm info tone and only shows actions when given", () => {
  const plain = ui.Notice({ children: "Kadan is updating." });
  assert.equal(plain.props.className, "notice info");
  assert.equal(plain.props.role, "status");
  assert.ok(!elements(plain).some(node => node.props?.className === "notice-actions"));

  let dismissed = 0;
  const warning = ui.Notice({ tone: "warning", className: "chat-inline-notice", children: "Paused.", actions: "Try", onDismiss: () => dismissed++ });
  assert.equal(warning.props.className, "notice warning chat-inline-notice");
  const close = elements(warning).find(node => node.type === "button");
  assert.equal(close.props["aria-label"], "Close");
  close.props.onClick();
  assert.equal(dismissed, 1);
});

test("StatusPill shows a dot plus text in one of five tones", () => {
  const pill = ui.StatusPill({ tone: "problem", children: "Failed" });
  assert.equal(pill.props.className, "status-pill problem");
  assert.equal(pill.props.children[0].type, "i");
  assert.equal(pill.props.children[1], "Failed");
  assert.equal(ui.StatusPill({ children: "Host" }).props.className, "status-pill muted");
});

test("Button maps variants to the one look and swaps in the busy label", () => {
  assert.equal(ui.Button({ children: "Edit" }).props.className, "button");
  assert.equal(ui.Button({ variant: "primary", children: "Save" }).props.className, "primary");
  assert.equal(ui.Button({ variant: "danger", children: "Delete" }).props.className, "button danger");
  assert.equal(ui.Button({ children: "Edit" }).props.type, "button");

  const saving = ui.Button({ variant: "primary", busy: true, children: "Save" });
  assert.equal(saving.props.children, "Saving…");
  assert.equal(saving.props.disabled, true);
  assert.equal(saving.props["aria-busy"], true);
  assert.equal(ui.Button({ busy: true, busyLabel: "Signing in…", children: "Finish sign-in" }).props.children, "Signing in…");
  assert.equal(ui.Button({ busy: false, disabled: true, children: "Save" }).props.disabled, true);
});

test("Choice marks one option and only reports a change", () => {
  const picked = [];
  const tree = ui.Choice({
    label: "Show",
    value: "all",
    options: [{ value: "all", label: "Everything" }, { value: "images", label: "Images" }],
    onChange: value => picked.push(value),
  });
  assert.equal(tree.props.role, "radiogroup");
  assert.equal(tree.props["aria-label"], "Show");
  const [all, images] = tree.props.children;
  assert.equal(all.props["aria-checked"], true);
  assert.equal(all.props.className, "selected");
  assert.equal(images.props["aria-checked"], false);
  all.props.onClick();
  images.props.onClick();
  assert.deepEqual(picked, ["images"]);
});

test("EmptyState and Loading share one look and can fill a screen", () => {
  const empty = ui.EmptyState({ children: "Trash is empty.", action: "New page" });
  assert.equal(empty.props.className, "empty-state");
  assert.equal(empty.props.children[1], "New page");
  assert.equal(ui.EmptyState({ fill: true, children: "x" }).props.className, "empty-state fill");

  const loading = ui.Loading({});
  assert.equal(loading.props.role, "status");
  assert.equal(loading.props.children[1].props.children, "Loading…");
  assert.equal(ui.Loading({ fill: true, children: "Loading routine…" }).props.className, "loading-state fill");
});
