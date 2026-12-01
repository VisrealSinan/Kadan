import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const source = ts.transpileModule(
  readFileSync(new URL("./AgentCard.tsx", import.meta.url), "utf8"),
  { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } },
).outputText;

function card(props) {
  const jsx = (type, props) => ({ type, props });
  const modules = {
    react: { useEffect() {}, useLayoutEffect() {}, useRef: current => ({ current }), useState: initial => [initial, () => {}] },
    "react/jsx-runtime": { jsx, jsxs: jsx },
    "lucide-react": {},
    "./Pet.tsx": { default: "Pet" },
  };
  const exports = {};
  runInNewContext(source, { exports, require: name => { assert.ok(name in modules, name); return modules[name]; } });
  return exports.default({ agentName: "Guide", sheet: null, mood: "idle", presence: "Ready", onClose() {}, ...props });
}

function elements(node) {
  if (!node || typeof node !== "object") return [];
  return [node, ...[node.props?.children].flat(Infinity).flatMap(child => elements(child ?? null))];
}

test("the agent card shows presence, one Agent settings button and a See memories link, with no Call placeholder", () => {
  const opened = [];
  const tree = card({ onOpenSettings: () => opened.push("settings"), onSeeMemories: () => opened.push("memories") });
  const all = elements(tree);
  const buttons = all.filter(node => node.type === "button");
  assert.deepEqual(buttons.map(button => [button.props.children].flat().at(-1)), ["Agent settings", "See memories"]);
  assert.equal(all.some(node => node.props?.disabled), false);
  assert.equal(all.some(node => typeof node.props?.className === "string" && node.props.className.includes("coming-soon")), false);
  buttons.forEach(button => button.props.onClick());
  assert.deepEqual(opened, ["settings", "memories"]);
  assert.equal(all.find(node => node.type === "p" && node.props.children === "Ready").type, "p");
});

test("the agent card supports external agents with only Change pet and a custom note", () => {
  const pets = [];
  const tree = card({ agentName: "Dot", presence: "Connected · just now", onEditPet: () => pets.push("pet"), note: "Coding teammate" });
  const all = elements(tree);
  const buttons = all.filter(node => node.type === "button");
  assert.deepEqual(buttons.map(button => button.props.children.at(-1)), ["Change pet"]);
  buttons[0].props.onClick();
  assert.deepEqual(pets, ["pet"]);
  assert.equal(all.find(node => node.props?.className === "agent-card-note").props.children, "Coding teammate");
});
