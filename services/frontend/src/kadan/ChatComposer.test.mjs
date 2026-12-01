import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { test } from "node:test";
import ts from "typescript";

// Render the shared composer with in-memory hooks; no UI is mounted and no microphone is used.
const modules = {
  react: `export const slots = [];
    export const cursor = { at: 0 };
    export const useEffect = () => {};
    export const useLayoutEffect = () => {};
    export const useCallback = fn => fn;
    export const useRef = current => ({ current });
    export function useState(initial) {
      const index = cursor.at++;
      if (!(index in slots)) slots[index] = initial;
      return [slots[index], value => { slots[index] = typeof value === "function" ? value(slots[index]) : value; }];
    }`,
  "./confirmLabels": "export const busyLabel = label => label === 'Stop' ? 'Stopping…' : label + '…';",
  "./popover": "export const usePopover = () => 'up';",
  "./ProblemMessage": "export default function ProblemMessage() {}",
  "./problem": "export class PlainError extends Error {}",
  "./ui": "export function Notice() {}",
  "./voiceInput": "export const microphoneUnavailable = () => null; export class VoiceInput {}",
};
const composerUrl = new URL("./ChatComposer.tsx", import.meta.url).href;
const loader = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (context.parentURL === composerUrl && specifier in modules) {
      return { url: `data:text/javascript,${encodeURIComponent(modules[specifier])}`, shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
  load(url, context, nextLoad) {
    if (url !== composerUrl) return nextLoad(url, context);
    const { outputText } = ts.transpileModule(readFileSync(new URL(url), "utf8"), {
      compilerOptions: { module: ts.ModuleKind.ESNext, jsx: ts.JsxEmit.ReactJSX },
    });
    return { format: "module", source: outputText, shortCircuit: true };
  },
});
const composer = await import(composerUrl);
const react = await import(`data:text/javascript,${encodeURIComponent(modules.react)}`);
loader.deregister();
const { default: ChatComposer, UnsentBanner, DiscardedNotice, appendDictation, isSendKey, MESSAGE_LIMIT } = composer;

function render(overrides = {}) {
  return ChatComposer({
    value: "Hello", onChange() {}, onSubmit() {}, canSend: true, label: "Message Haru", placeholder: "Message Haru",
    ...overrides,
  });
}
function elements(node) {
  if (!node || typeof node !== "object") return [];
  return [node, ...[node.props?.children, node.props?.actions].flat(Infinity).flatMap(elements)];
}
const named = (tree, name) => elements(tree).find(node => node.props?.["aria-label"] === name);
const byType = (tree, type) => elements(tree).find(node => node.type === type);
const key = (overrides = {}) => {
  let prevented = false;
  return {
    key: "Enter", shiftKey: false, nativeEvent: {},
    get defaultPrevented() { return prevented; },
    preventDefault() { prevented = true; },
    ...overrides,
  };
};

test("problem, unsent banner, notices and status sit above the box in that order, footer below", () => {
  const unsent = { content: "Hi", onRetry() {}, onEdit() {}, onDiscard() {} };
  const tree = render({ problem: "problem", unsent, notices: "notices", status: "status", footer: "footer" });
  const children = tree.props.children.flat().filter(Boolean);
  const order = children.map(child => typeof child === "string" ? child : child.type === UnsentBanner ? "unsent" : child.type);
  assert.deepEqual(order.filter(item => typeof item === "string"), ["problem", "unsent", "notices", "status", "form", "footer"]);
});

test("Send follows canSend, and Enter sends while Shift+Enter makes a new line", () => {
  const sent = [];
  const tree = render({ onSubmit: () => sent.push(true) });
  const send = named(tree, "Send");
  assert.equal(send.props.type, "submit");
  assert.equal(send.props.disabled, false);
  assert.equal(send.props.title, "Send · Enter");
  const field = byType(tree, "textarea");
  field.props.onKeyDown(key({ shiftKey: true }));
  field.props.onKeyDown(key({ nativeEvent: { isComposing: true } }));
  assert.deepEqual(sent, []);
  field.props.onKeyDown(key());
  byType(tree, "form").props.onSubmit({ preventDefault() {} });
  assert.deepEqual(sent, [true, true]);

  const blocked = render({ canSend: false, onSubmit: () => sent.push(false) });
  assert.equal(named(blocked, "Send").props.disabled, true);
  byType(blocked, "textarea").props.onKeyDown(key());
  assert.deepEqual(sent, [true, true]);
});

test("a screen's key handler can take over Enter", () => {
  const sent = [];
  const tree = render({ onSubmit: () => sent.push(true), onKeyDown: event => event.preventDefault() });
  byType(tree, "textarea").props.onKeyDown(key());
  assert.deepEqual(sent, []);
});

test("Stop sits next to Send with a visible label and a busy label while stopping", () => {
  let stopped = 0;
  const tree = render({ onStop: () => stopped++, stopHint: "Stops replies." });
  const actions = byType(tree, "form").props.children.find(child => child?.props?.className === "composer-bar")
    .props.children.find(child => child?.props?.className === "send-actions").props.children.flat().filter(Boolean);
  const stop = actions.find(node => node.props?.className === "send stop");
  assert.ok(actions.indexOf(stop) < actions.findIndex(node => node.props?.["aria-label"] === "Send"));
  assert.ok(stop.props.children.includes("Stop"));
  stop.props.onClick();
  assert.equal(stopped, 1);
  const help = elements(tree).find(node => node.props?.id === stop.props["aria-describedby"]);
  assert.equal(help.props.children, "Stops replies.");
  const stopping = elements(render({ onStop() {}, stopping: true })).find(node => node.props?.className === "send stop");
  assert.equal(stopping.props.disabled, true);
  assert.ok(stopping.props.children.includes("Stopping…"));
  const held = elements(render({ onStop() {}, stopDisabled: true })).find(node => node.props?.className === "send stop");
  assert.equal(held.props.disabled, true);
  assert.ok(held.props.children.includes("Stop"));
  assert.equal(elements(render()).find(node => node.props?.className === "send stop"), undefined);
});

test("attach comes first on the left, then voice, then the screen's tools", () => {
  const chosen = [];
  const tree = render({
    attach: { label: "Attach files", accept: "image/png", onFiles: files => chosen.push(files) },
    voice: true,
    tools: "tools",
  });
  const left = elements(tree).find(node => node.props?.className === "composer-tools").props.children.flat().filter(Boolean);
  assert.equal(left[0].props["aria-label"], "Attach files");
  assert.equal(left[1].props["aria-label"], "Record a voice message");
  assert.equal(left.at(-1), "tools");
  const input = elements(tree).find(node => node.type === "input");
  assert.equal(input.props.accept, "image/png");
  const target = { files: ["a.png"], value: "a.png" };
  input.props.onChange({ target });
  assert.deepEqual(chosen, [["a.png"]]);
  assert.equal(target.value, "");
  assert.equal(named(render(), "Attach files"), undefined);
  assert.equal(named(render(), "Record a voice message"), undefined);
});

test("voice is unavailable while the box is locked or a message is sending", () => {
  assert.equal(named(render({ voice: true, disabled: true }), "Record a voice message").props.disabled, true);
  assert.equal(named(render({ voice: true, sending: true }), "Record a voice message").props.disabled, true);
  assert.equal(named(render({ voice: true }), "Record a voice message").props.disabled, false);
});

test("extra actions and More options come before Stop and Send", () => {
  const tree = render({ actions: "actions", more: [{ label: "Save as note", onSelect() {} }] });
  const right = elements(tree).find(node => node.props?.className === "send-actions").props.children.flat().filter(Boolean);
  assert.equal(right[0], "actions");
  assert.equal(right[1].props.items[0].label, "Save as note");
  assert.equal(right.at(-1).props["aria-label"], "Send");
  const none = elements(render({ more: [] })).find(node => node.props?.className === "send-actions").props.children.flat().filter(Boolean);
  assert.equal(none.length, 1);
});

test("a More options item with checked is an on/off switch", () => {
  const tree = render({ more: [{ label: "Ask me before making changes", checked: true, onSelect() {} }, { label: "Attach pictures", onSelect() {} }] });
  const menu = elements(tree).find(node => node.props?.className === "send-actions").props.children.flat().filter(Boolean)[0];
  assert.equal(menu.props.items[0].checked, true);
  assert.equal(menu.props.items[1].checked, undefined);
});

test("the unsent banner says the message didn't send, with Try again, Edit and Discard", () => {
  const calls = [];
  const banner = UnsentBanner({ message: {
    content: "See you soon", details: "file",
    onRetry: () => calls.push("retry"), onEdit: () => calls.push("edit"), onDiscard: () => calls.push("discard"),
  } });
  assert.equal(banner.props.tone, "warning");
  assert.ok(elements(banner).some(node => node.props?.children === "This message didn't send."));
  assert.ok(elements(banner).some(node => node.props?.children === "See you soon"));
  const buttons = elements(banner).filter(node => node.type === "button");
  assert.deepEqual(buttons.map(node => node.props["aria-label"] ?? node.props.children), ["Try again", "Edit", "Discard message"]);
  for (const button of buttons) button.props.onClick();
  assert.deepEqual(calls, ["retry", "edit", "discard"]);
  const blocked = UnsentBanner({ message: { content: "", retryDisabled: true, onRetry() {}, onEdit() {}, onDiscard() {} } });
  assert.deepEqual(elements(blocked).filter(node => node.type === "button").map(node => Boolean(node.props.disabled)), [true, false, false]);
});

test("a discarded message offers Undo", () => {
  let undone = 0;
  const notice = DiscardedNotice({ notice: { onUndo: () => undone++, onDismiss() {} } });
  assert.equal(notice.props.children, "Message discarded.");
  notice.props.actions.props.onClick();
  assert.equal(undone, 1);
});

test("useUndoDiscard keeps one discarded message until it is undone or cleared", () => {
  const restored = [];
  const use = () => { react.cursor.at = 0; return composer.useUndoDiscard(value => restored.push(value)); };
  react.slots.length = 0;
  assert.equal(use().notice, null);
  use().discard("first");
  use().notice.onUndo();
  assert.deepEqual(restored, ["first"]);
  assert.equal(use().notice, null);
  use().discard("second");
  use().clear();
  assert.equal(use().notice, null);
  use().discard("third");
  use().notice.onDismiss();
  assert.equal(use().notice, null);
  assert.deepEqual(restored, ["first"]);
});

test("dictation joins the draft on a new line and refuses to overflow it", () => {
  assert.equal(appendDictation("", "hello"), "hello");
  assert.equal(appendDictation("Hi", "there"), "Hi\nthere");
  assert.throws(() => appendDictation("x".repeat(MESSAGE_LIMIT), "more"), /Shorten your draft/);
});

test("only a plain Enter outside text composition sends", () => {
  assert.equal(isSendKey({ key: "Enter", shiftKey: false }), true);
  assert.equal(isSendKey({ key: "Enter", shiftKey: true }), false);
  assert.equal(isSendKey({ key: "Enter", shiftKey: false, nativeEvent: { isComposing: true } }), false);
  assert.equal(isSendKey({ key: "a", shiftKey: false }), false);
});
