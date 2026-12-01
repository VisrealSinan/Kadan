import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const source = ts.transpileModule(readFileSync(new URL("./ChatStatusLine.tsx", import.meta.url), "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
}).outputText;

function line(props) {
  const jsx = (type, props) => ({ type, props });
  const modules = {
    "react/jsx-runtime": { jsx, jsxs: jsx },
    "./agentRuns": { CHAT_FIX_LABEL: { "set-up": "Set up chat", "finish-setup": "Finish setup", settings: "Open Settings" } },
    "./ProblemMessage": { ProblemDetails: "ProblemDetails" },
  };
  const exports = {};
  runInNewContext(source, { exports, require: name => modules[name] });
  return exports.default(props);
}
const children = node => [node.props.children].flat(Infinity).filter(Boolean);

test("no status renders nothing", () => {
  assert.equal(line({ status: null }), null);
  assert.equal(line({ status: undefined }), null);
});

test("a status shows its words, a fix button that opens Settings, and service text under Details", () => {
  let opened = 0;
  const tree = line({
    status: { text: "Dot needs your help to reply.", tone: "warn", detail: "worker crashed", fix: "set-up" },
    onFix: () => opened++,
  });
  assert.equal(tree.props.role, "status");
  assert.match(tree.props.className, /composer-status chat-status warn/);
  const parts = children(tree);
  assert.equal(parts.find(node => node.type === "span" && node.props.children === "Dot needs your help to reply.").type, "span");
  const button = parts.find(node => node.type === "button");
  assert.equal(button.props.children, "Set up chat");
  button.props.onClick();
  assert.equal(opened, 1);
  assert.equal(parts.find(node => node.type === "ProblemDetails").props.detail, "worker crashed");
});

test("a fix without a way to open it shows no button, and extra actions follow the words", () => {
  const tree = line({ status: { text: "Making your picture…", tone: "busy", fix: "settings" }, action: "stop" });
  const parts = children(tree);
  assert.equal(parts.some(node => node.type === "button"), false);
  assert.ok(parts.includes("stop"));
});
