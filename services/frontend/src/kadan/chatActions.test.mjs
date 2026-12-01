import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";
import * as chatActions from "./chatActions.ts";

test("search counts say what they count", () => {
  assert.equal(chatActions.searchCount("", 0, 3), "");
  assert.equal(chatActions.searchCount("cat", -1, 0), "No matches");
  assert.equal(chatActions.searchCount("cat", 0, 1), "1 of 1 match");
  assert.equal(chatActions.searchCount("cat", 1, 4), "2 of 4 matches");
});

test("a new chat greets by name and its starters fill the message box", () => {
  const exports = {};
  const jsx = (type, props) => ({ type, props });
  runInNewContext(ts.transpileModule(readFileSync(new URL("./ChatWelcome.tsx", import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  }).outputText, { exports, require: name => ({ "react/jsx-runtime": { jsx, jsxs: jsx }, "./chatActions": chatActions })[name] });
  const all = node => !node || typeof node !== "object" ? [] : [node, ...[node.props?.children].flat(Infinity).flatMap(all)];
  const picked = [];
  const nodes = all(exports.default({ name: "Haru", hint: "Only you and Haru can see this chat.", onPick: text => picked.push(text) }));
  assert.equal(nodes.find(node => node.type === "h2").props.children, "Say hello to Haru");
  assert.equal(nodes.find(node => node.type === "p").props.children, "Only you and Haru can see this chat.");
  const starters = nodes.filter(node => node.type === "button");
  assert.deepEqual(starters.map(node => node.props.children), [...chatActions.CHAT_STARTERS]);
  starters[1].props.onClick();
  assert.deepEqual(picked, [chatActions.CHAT_STARTERS[1]]);
  const quiet = all(exports.default({ name: "Haru" }));
  assert.equal(quiet.some(node => node.type === "button" || node.type === "p"), false);
});
