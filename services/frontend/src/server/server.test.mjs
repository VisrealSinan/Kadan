import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

function load(file, modules = {}, globals = {}) {
  const source = ts.transpileModule(readFileSync(new URL(file, import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const exports = {};
  runInNewContext(source, { ...globals, exports, require: (name) => modules[name] ?? {} });
  return exports;
}

const settings = load("../hikari/api/settings.ts", { "../data/models": load("../hikari/data/models.ts") });
const abilities = load("./abilities.ts", { "../hikari/api/settings": settings });
const historyHelpers = load("./history.ts");
const problemJsx = (type, props) => ({ type, props });
const problemModule = load("../kadan/problem.ts");
const problemMessage = load("../kadan/ProblemMessage.tsx", {
  "./problem": problemModule,
  "lucide-react": { X: "X" },
  "react/jsx-runtime": { jsx: problemJsx, jsxs: problemJsx },
});

/** Render function components (such as ProblemMessage) so their markup can be searched. */
function expand(node) {
  if (!node || typeof node !== "object") return node;
  if (Array.isArray(node)) return node.map(expand);
  if (typeof node.type === "function") return expand(node.type(node.props));
  if (!node.props || !("children" in node.props)) return node;
  return { ...node, props: { ...node.props, children: expand(node.props.children) } };
}
const plain = (value) => JSON.parse(JSON.stringify(value));

const model = (status, extra = {}) => ({
  id: "m", display_name: "Model (experimental)", status, total_bytes: 0, estimated_bytes: 1000,
  downloaded_bytes: 0, error: null, ...extra,
});
const row = (id, m) => ({ capability: { id, label: id }, model: m });

const flushAsync = () => new Promise((resolve) => setImmediate(resolve));

function findNodes(node, predicate, results = []) {
  if (!node || typeof node !== "object") return results;
  if (Array.isArray(node)) {
    for (const child of node) findNodes(child, predicate, results);
    return results;
  }
  if (predicate(node)) results.push(node);
  if (node.props && "children" in node.props) findNodes(node.props.children, predicate, results);
  return results;
}

function textContent(node) {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(textContent).join("");
  if (typeof node === "object" && node.props && "children" in node.props) return textContent(node.props.children);
  return "";
}

test("buildDeleteMessagePayload forwards resource fields and keeps compaction/memory cursors valid", () => {
  const system = { id: "system", role: "system", content: "Instructions", created_at: "2026-01-01T00:00:00Z", resource_ids: [], attachment_ids: [], sources: [] };
  const first = { id: "first", role: "user", content: "Hi", created_at: "2026-01-01T00:01:00Z", resource_ids: [], attachment_ids: [], sources: [] };
  const second = { id: "second", role: "assistant", content: "Hello", created_at: "2026-01-01T00:02:00Z", resource_ids: [], attachment_ids: [], sources: [] };
  const baseChat = {
    id: "chat",
    kind: "conversation",
    title: "Chat",
    markdown: "",
    parent_id: null,
    tags: ["daily"],
    sources: [{ label: "Docs", url: "https://example.com" }],
    attachment_ids: ["att-1"],
    version: 3,
    messages: [system, first, second],
    compacted_summary: "Earlier summary",
    compacted_through_message_id: "first",
    compacted_at: "2026-01-01T00:05:00Z",
    memory_extracted_through_message_id: "second",
  };

  // Unrelated message deletion preserves all required fields and omits cursor fields.
  const unrelated = plain(historyHelpers.buildDeleteMessagePayload(
    { ...baseChat, compacted_through_message_id: "system", memory_extracted_through_message_id: "system" },
    "second",
  ));
  assert.deepEqual(unrelated, {
    expected_version: 3,
    kind: "conversation",
    title: "Chat",
    markdown: "",
    parent_id: null,
    tags: ["daily"],
    sources: [{ label: "Docs", url: "https://example.com" }],
    attachment_ids: ["att-1"],
    messages: [system, first],
  });

  // Deleting the compaction anchor shifts it to the preceding message.
  const shiftedCompaction = plain(historyHelpers.buildDeleteMessagePayload(baseChat, "first"));
  assert.equal(shiftedCompaction.compacted_summary, "Earlier summary");
  assert.equal(shiftedCompaction.compacted_through_message_id, "system");
  assert.equal(shiftedCompaction.compacted_at, "2026-01-01T00:05:00Z");
  assert.equal("memory_extracted_through_message_id" in shiftedCompaction, false);

  // Deleting the very first message clears compaction instead of leaving a dangling anchor.
  const clearedCompaction = plain(historyHelpers.buildDeleteMessagePayload(
    { ...baseChat, compacted_through_message_id: "system", memory_extracted_through_message_id: "system" },
    "system",
  ));
  assert.equal(clearedCompaction.compacted_summary, null);
  assert.equal(clearedCompaction.compacted_through_message_id, null);
  assert.equal(clearedCompaction.compacted_at, null);
  assert.equal(clearedCompaction.memory_extracted_through_message_id, null);

  // Deleting the memory extraction cursor shifts it to the preceding message.
  const shiftedMemory = plain(historyHelpers.buildDeleteMessagePayload(baseChat, "second"));
  assert.equal(shiftedMemory.memory_extracted_through_message_id, "first");
  assert.equal("compacted_through_message_id" in shiftedMemory, false);

  // Unknown message ID produces null so no spurious PUT is sent.
  assert.equal(historyHelpers.buildDeleteMessagePayload(baseChat, "missing"), null);
});

test("AgentHistory asks with the confirmation dialog before deleting and updates counts and empty state", async () => {
  const system = { id: "system", role: "system", content: "Instructions", created_at: "", resource_ids: [], attachment_ids: [], sources: [] };
  const first = { id: "first", role: "user", content: "Hi", created_at: "", resource_ids: [], attachment_ids: [], sources: [] };
  const second = { id: "second", role: "assistant", content: "Hello", created_at: "", resource_ids: [], attachment_ids: [], sources: [] };
  const original = {
    id: "chat", kind: "conversation", title: "Chat", markdown: "", parent_id: null,
    tags: [], sources: [], attachment_ids: [], version: 3, messages: [system, first, second],
  };
  const states = [original, 50, "", null, null, 0];
  let stateIndex = 0;
  let requests = [];
  let pending;
  const jsx = (type, props) => ({ type, props });
  const { default: AgentHistory } = load("./AgentHistory.tsx", {
    react: {
      useState: () => {
        const index = stateIndex++;
        return [states[index], (next) => { states[index] = typeof next === "function" ? next(states[index]) : next; }];
      },
      useEffect() {},
    },
    "react/jsx-runtime": { jsx, jsxs: jsx },
    "../kadan/ConfirmDialog": { default: "ConfirmDialog" },
    "../kadan/ProblemMessage": problemMessage,
    "./history": historyHelpers,
    "./api": {
      formatWhen: () => "",
      storagePath: (key) => `/tsuchi/api/agents/${key}`,
      useAction: () => ({
        busy: false,
        error: "",
        setError() {},
        run: (work) => { pending = work(); return pending; },
      }),
      async sendJson(path, method, body) {
        requests.push({ path, method, body });
        return { ...states[0], version: states[0].version + 1, messages: body.messages };
      },
    },
  });

  const agent = { key: "mi", name: "Mi" };
  const render = () => {
    stateIndex = 0;
    return AgentHistory({ agent });
  };

  const dialogOf = (tree) => findNodes(tree, (n) => n.type === "ConfirmDialog")[0];

  // Clicking trash opens the confirmation dialog without sending a PUT yet.
  let tree = render();
  assert.equal(dialogOf(tree), undefined);
  const [firstDeleteIcon] = findNodes(tree, (n) => n.type === "button" && n.props["aria-label"] === "Delete message");
  firstDeleteIcon.props.onClick();
  assert.equal(requests.length, 0);

  // Closing the dialog sends nothing.
  tree = render();
  const dialog = dialogOf(tree);
  assert.equal(dialog.props.title, "Delete this message?");
  assert.equal(dialog.props.message, "It's deleted from your chat with Mi. This can't be undone.");
  assert.equal(dialog.props.confirm, "Delete");
  dialog.props.onClose();
  tree = render();
  assert.equal(dialogOf(tree), undefined);
  assert.equal(requests.length, 0);

  // Confirming Delete sends the PUT and updates the list and singular message count.
  findNodes(tree, (n) => n.type === "button" && n.props["aria-label"] === "Delete message")[0].props.onClick();
  tree = render();
  await dialogOf(tree).props.onConfirm();
  await flushAsync();

  assert.equal(requests.length, 1);
  assert.deepEqual(plain(requests[0]), {
    path: "/tsuchi/api/agents/mi/resources/chat",
    method: "PUT",
    body: {
      expected_version: 3,
      kind: "conversation",
      title: "Chat",
      markdown: "",
      parent_id: null,
      tags: [],
      sources: [],
      attachment_ids: [],
      messages: [system, second],
    },
  });
  tree = render();
  assert.match(textContent(tree), /1 message\./);

  // Deleting the last remaining visible message shows the empty chat state.
  findNodes(tree, (n) => n.type === "button" && n.props["aria-label"] === "Delete message")[0].props.onClick();
  tree = render();
  await dialogOf(tree).props.onConfirm();
  await flushAsync();
  tree = render();
  assert.match(textContent(tree), /No messages in this chat\./);
});

test("AgentHistory shows the problem with Try again on delete conflict and reloads when clicked", async () => {
  const first = { id: "first", role: "user", content: "Hi", created_at: "", resource_ids: [], attachment_ids: [], sources: [] };
  const original = {
    id: "chat", kind: "conversation", title: "Chat", markdown: "", parent_id: null,
    tags: [], sources: [], attachment_ids: [], version: 3, messages: [first],
  };
  const states = [original, 50, "", null, null, 0];
  let stateIndex = 0;
  let actionError = "";
  let pending;
  const jsx = (type, props) => ({ type, props });
  const { default: AgentHistory } = load("./AgentHistory.tsx", {
    react: {
      useState: () => {
        const index = stateIndex++;
        return [states[index], (next) => { states[index] = typeof next === "function" ? next(states[index]) : next; }];
      },
      useEffect() {},
    },
    "react/jsx-runtime": { jsx, jsxs: jsx },
    "../kadan/ConfirmDialog": { default: "ConfirmDialog" },
    "../kadan/ProblemMessage": problemMessage,
    "./history": historyHelpers,
    "./api": {
      formatWhen: () => "",
      storagePath: (key) => `/tsuchi/api/agents/${key}`,
      useAction: () => ({
        busy: false,
        error: actionError,
        setError: (next) => { actionError = next; },
        run: (work) => {
          pending = work().catch((err) => {
            actionError = err;
            return undefined;
          });
          return pending;
        },
      }),
      async sendJson() {
        throw Object.assign(new Error("Resource version conflict"), { name: "ApiError", status: 409 });
      },
    },
  });

  const agent = { key: "mi", name: "Mi" };
  const render = () => {
    stateIndex = 0;
    return AgentHistory({ agent });
  };

  let tree = render();
  findNodes(tree, (n) => n.type === "button" && n.props["aria-label"] === "Delete message")[0].props.onClick();
  tree = render();
  await findNodes(tree, (n) => n.type === "ConfirmDialog")[0].props.onConfirm();
  await flushAsync();

  tree = expand(render());
  const [li] = findNodes(tree, (n) => n.type === "li");
  const [alert] = findNodes(li, (n) => n.props?.role === "alert");
  assert.ok(alert);
  assert.match(textContent(alert), /This item changed somewhere else\./);
  assert.match(textContent(findNodes(alert, (n) => n.type === "details")[0]), /Resource version conflict \(error 409\)/);
  const [reloadBtn] = findNodes(alert, (n) => n.type === "button" && textContent(n) === "Try again");
  assert.ok(reloadBtn);

  reloadBtn.props.onClick();
  assert.equal(actionError, "");
  assert.equal(states[5], 1);
});

test("abilities use plain names and states for each model's download", () => {
  const ready = abilities.toAbility(row("inkling-2-mini", model("complete")));
  assert.equal(ready.name, "Chat & thinking");
  assert.equal(ready.state, "ready");
  assert.equal(ready.modelName, "Model");

  const downloading = abilities.toAbility(row("flux.2-klein-4b", model("downloading", { total_bytes: 200, downloaded_bytes: 50 })));
  assert.equal(downloading.name, "Images");
  assert.equal(downloading.state, "downloading");
  assert.equal(downloading.progress, 25);

  assert.equal(abilities.toAbility(row("qwen3-asr-1.7b", model("not_downloaded"))).state, "needs_download");
  assert.equal(abilities.toAbility(row("qwen3-asr-1.7b", model("failed"))).state, "failed");
  assert.equal(abilities.toAbility(row("qwen3-asr-1.7b", model("downloading"))).state, "waiting");
  assert.equal(abilities.toAbility(row("flux.2-klein-4b", null)).state, "not_running");
});

test("the AI models summary says how many abilities are ready", () => {
  const list = (...states) => states.map((state) => ({ state }));
  assert.equal(abilities.modelsSummary(list("ready", "ready")).title, "Everything is ready");
  assert.equal(abilities.modelsSummary(list("ready", "ready")).tone, "ok");
  assert.equal(abilities.modelsSummary(list("ready", "downloading")).tone, "busy");
  assert.equal(abilities.modelsSummary(list("waiting")).title, "Downloading…");
  const missing = abilities.modelsSummary(list("ready", "needs_download"));
  assert.equal(missing.tone, "warn");
  assert.match(missing.detail, /1 of 2 abilities are ready/);
});

test("old /server addresses for moved pages open the matching Settings section", () => {
  const sections = load("../kadan/settings/sections.ts");
  const moved = load("./movedToSettings.ts", { "../kadan/settings/sections": sections });
  assert.equal(moved.movedSection("/server/models"), "ai-models");
  assert.equal(moved.movedSection("/server/models/extra"), "ai-models");
  assert.equal(moved.movedSection("/server"), null);
  assert.equal(moved.movedSection("/server/agent/memories"), null);
  assert.equal(moved.movedSection("/server/toString"), null);
  assert.equal(moved.settingsAddress("ai-models"), "/#settings/ai-models");
});

test("Activity and memory labels avoid technical terms", () => {
  const stub = new Proxy({}, { get: () => () => null });
  const activity = load("./ActivityPage.tsx", { react: { useState: (v) => [v, () => {}] }, "react/jsx-runtime": stub, "./api": stub, "./common": stub });
  assert.equal(activity.REQUEST_LABEL.LLM, "Chat reply");
  assert.equal(activity.REQUEST_LABEL.STT, "Dictation");
  assert.equal(activity.requestOutcome({ status: 200 }).label, "Done");
  assert.equal(activity.requestOutcome({ status: 503 }).label, "Failed");
  assert.equal(activity.duration(850), "850 ms");
  assert.equal(activity.duration(2400), "2.4 s");
  assert.equal(activity.duration(125000), "2 min 5 s");

  const home = load("./HomePage.tsx", { "react-router": stub, "lucide-react": stub, "react/jsx-runtime": stub });
  assert.equal(home.meterLabel("GPU 0 memory used"), "Graphics card 1 memory");
  assert.equal(home.meterLabel("System RAM used"), "Computer memory");
});

test("This computer summarizes Kadan's services in one line", () => {
  const stub = new Proxy({}, { get: () => () => null });
  const page = load("./ThisComputer.tsx", { react: { useState: (v) => [v, () => {}], useEffect() {}, useCallback: (f) => f }, "react/jsx-runtime": stub, "lucide-react": stub, "../kadan/desktop": stub, "./common": stub });
  const status = (running, ...phases) => ({ running, services: phases.map((phase) => ({ phase })) });
  assert.equal(page.hostSummary(status(true, "running", "running", "running")).label, "Running on this computer");
  assert.equal(page.hostSummary(status(true, "running", "starting", "stopped")).label, "Starting…");
  assert.equal(page.hostSummary(status(false, "stopped", "stopped", "stopped")).label, "Stopped");
  assert.equal(page.hostSummary(status(true, "running", "error", "running")).tone, "problem");
});

test("Kadan names where it runs in plain words", () => {
  const stub = new Proxy({}, { get: () => () => null });
  const settings = load("../kadan/ServerSettings.tsx", { react: stub, "react/jsx-runtime": stub, "lucide-react": stub, "./desktop": stub });
  assert.equal(settings.runLocationLabel({ mode: "host", active_host: "http://10.0.0.2:8000" }), "This computer");
  assert.equal(settings.runLocationLabel({ mode: "connect", active_host: "http://10.0.0.2:8000" }), "http://10.0.0.2:8000");
  assert.equal(settings.runLocationLabel({ active_host: "http://10.0.0.2:8000" }), "This computer");
});
