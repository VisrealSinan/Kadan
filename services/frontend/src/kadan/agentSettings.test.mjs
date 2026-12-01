import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const source = ts.transpileModule(
  readFileSync(new URL("./agentSettings.ts", import.meta.url), "utf8"),
  { compilerOptions: { module: ts.ModuleKind.CommonJS } },
).outputText;
const plain = value => JSON.parse(JSON.stringify(value));

let calls, replies;
const exports = {};
runInNewContext(source, {
  exports,
  require: name => ({
    react: { createContext: value => ({ value }) },
    "./api": {
      agentPath: key => `/agents/${key}`,
      async api(...args) {
        calls.push(args);
        const next = replies.shift();
        if (next instanceof Error) throw next;
        return next;
      },
    },
    "./profile": {
      saveProfile: async (profile, change) => {
        calls.push(["save", profile.version, change]);
        const next = replies.shift();
        if (next instanceof Error) throw next;
        return next;
      },
    },
  })[name],
});
const { deleteConfirmed, saveAgentName, saveProfileRetrying } = exports;
beforeEach(() => { calls = []; replies = []; });

test("deleting the agent needs its name, in any letter case", () => {
  assert.equal(deleteConfirmed("Mi", "Mi"), true);
  assert.equal(deleteConfirmed("  mI ", "Mi"), true);
  assert.equal(deleteConfirmed("Mi Delete", "Mi"), false);
  assert.equal(deleteConfirmed("M", "Mi"), false);
  assert.equal(deleteConfirmed("", " "), false);
});

test("saving a name sends the name it replaces", async () => {
  replies.push({ key: "mi", name: "Ember" });
  assert.deepEqual(plain(await saveAgentName({ key: "mi", name: "Mi" }, "Ember")), { agent: { key: "mi", name: "Ember" } });
  assert.deepEqual(plain(calls), [["/agents/mi", { name: "Ember", expected_name: "Mi" }, "PUT"]]);
});

test("a failed name save reads the current agent and hands back both", async () => {
  const failure = new Error("Agent name changed");
  replies.push(failure, { key: "mi", name: "Changed elsewhere" });
  const result = await saveAgentName({ key: "mi", name: "Mi" }, "Ember");
  assert.equal(result.error, failure);
  assert.equal(result.agent.name, "Changed elsewhere");
  assert.deepEqual(plain(calls.at(-1)), ["/agents/mi"]);
});

test("a name save whose answer was lost counts as saved when the agent already has the name", async () => {
  replies.push(new Error("Connection lost"), { key: "mi", name: "Ember" });
  const result = await saveAgentName({ key: "mi", name: "Mi" }, "Ember");
  assert.equal(result.error, undefined);
  assert.equal(result.agent.name, "Ember");
});

test("a name save that can't reach Kadan keeps the agent it had", async () => {
  const failure = new Error("offline");
  replies.push(failure, new Error("still offline"));
  const agent = { key: "mi", name: "Mi" };
  const result = await saveAgentName(agent, "Ember");
  assert.equal(result.agent, agent);
  assert.equal(result.error, failure);
});

test("a failed profile save reads the profile again and tries once more", async () => {
  const saved = { display_name: "Sam", version: 3 };
  replies.push(new Error("Version conflict"), { display_name: "Old", version: 2 }, saved);
  assert.equal(await saveProfileRetrying({ display_name: "Old", version: 1 }, { display_name: "Sam" }), saved);
  assert.deepEqual(plain(calls), [
    ["save", 1, { display_name: "Sam" }],
    ["/profile"],
    ["save", 2, { display_name: "Sam" }],
  ]);
});

test("a profile save is done when the reread profile already has the name", async () => {
  const current = { display_name: "Sam", version: 2 };
  replies.push(new Error("Connection lost"), current);
  assert.equal(await saveProfileRetrying({ display_name: "Old", version: 1 }, { display_name: "Sam" }), current);
  assert.equal(calls.length, 2);
});

test("a profile save that can't reread the profile reports the first problem", async () => {
  const failure = new Error("offline");
  replies.push(failure, new Error("still offline"));
  await assert.rejects(saveProfileRetrying({ display_name: "Old", version: 1 }, { display_name: "Sam" }), error => error === failure);
});
