import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import React from "react";
import * as jsxRuntime from "react/jsx-runtime";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

function plain(value) {
  return structuredClone(value);
}

function loadTs(relativePath, modules = {}, globals = {}) {
  const source = ts.transpileModule(
    readFileSync(new URL(relativePath, import.meta.url), "utf8"),
    {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        jsx: ts.JsxEmit.ReactJSX,
        target: ts.ScriptTarget.ES2022,
      },
    },
  ).outputText;
  const exports = {};
  runInNewContext(source, {
    exports,
    require: (name) => modules[name] ?? {},
    ...globals,
  });
  return exports;
}

function makeStatus(overrides = {}) {
  return {
    can_manage: true,
    owner_password_configured: true,
    tailscale: {
      installed: true,
      platform: "linux",
      state: "connected",
      backend_state: "Running",
      online: true,
      dns_name: "home-pc.tail1234.ts.net",
      https_url: "https://home-pc.tail1234.ts.net",
      tailnet_name: "owner@example.com",
      account_name: "owner@example.com",
      auth_url: null,
      https_capable: true,
      funnel_capable: true,
      serve_enabled: false,
      funnel_enabled: false,
      sharing_mode: "off",
      target_port: 8000,
      conflict_target: null,
      activation_url: null,
      activation_kind: null,
      download_url: "https://tailscale.com/download/linux",
      permission_denied: false,
      message: "Tailscale is connected.",
      error_code: null,
      ...(overrides.tailscale || {}),
    },
    saved: {
      public_url: null,
      tailnet_url: null,
      provider: null,
      tailscale_serve_enabled: false,
      tailscale_funnel_enabled: false,
      updated_at: null,
      ...(overrides.saved || {}),
    },
    ...(overrides.root || {}),
  };
}

test("remoteAccess helpers call expected API endpoints", async () => {
  const calls = [];
  const mod = loadTs("./remoteAccess.ts", {
    "./api": {
      api: async (path, body, method) => {
        calls.push({ path, body, method });
        return { ok: true };
      },
    },
  });

  await mod.getRemoteAccessStatus();
  await mod.startTailscaleLogin();
  await mod.setTailscaleSharing("funnel");

  assert.deepEqual(plain(calls), [
    { path: "/remote-access/status", body: undefined, method: undefined },
    { path: "/remote-access/tailscale/login", body: {}, method: "POST" },
    { path: "/remote-access/tailscale/sharing", body: { mode: "funnel" }, method: "POST" },
  ]);
});

test("deriveTailscaleSetupSteps and badges reflect every guided setup stage", () => {
  const mod = loadTs("./remoteAccess.ts");

  // 1. Missing owner password.
  const noPassword = makeStatus({
    root: { owner_password_configured: false },
    tailscale: { installed: false, state: "not_installed", https_url: null },
  });
  assert.deepEqual(plain(mod.remoteAccessOverallBadge(noPassword)), {
    label: "Password needed",
    tone: "warn",
  });
  assert.deepEqual(
    plain(mod.deriveTailscaleSetupSteps(noPassword)).map((s) => [s.id, s.state]),
    [
      ["password", "current"],
      ["install", "upcoming"],
      ["signin", "upcoming"],
      ["sharing", "upcoming"],
    ],
  );

  // 2. Password set, Tailscale not installed.
  const notInstalled = makeStatus({
    tailscale: { installed: false, state: "not_installed", https_url: null },
  });
  assert.deepEqual(plain(mod.remoteAccessOverallBadge(notInstalled)), {
    label: "Install Tailscale",
    tone: "",
  });
  assert.equal(mod.deriveTailscaleSetupSteps(notInstalled)[1].state, "current");

  // 3. Installed, needs sign-in.
  const needsLogin = makeStatus({
    tailscale: { state: "needs_login", https_url: null },
  });
  assert.deepEqual(plain(mod.remoteAccessOverallBadge(needsLogin)), {
    label: "Finish setup",
    tone: "warn",
  });
  assert.equal(mod.deriveTailscaleSetupSteps(needsLogin)[2].state, "current");

  // 4. Connected, sharing off.
  const readyToEnable = makeStatus();
  assert.deepEqual(plain(mod.remoteAccessOverallBadge(readyToEnable)), {
    label: "Ready to turn on",
    tone: "warn",
  });
  assert.equal(mod.deriveTailscaleSetupSteps(readyToEnable)[3].state, "current");
  assert.equal(mod.activeRemoteAddress(readyToEnable), null);

  // 5. Private Tailnet access enabled.
  const tailnetOn = makeStatus({
    tailscale: { serve_enabled: true, sharing_mode: "tailnet" },
  });
  assert.deepEqual(plain(mod.remoteAccessOverallBadge(tailnetOn)), {
    label: "Private access on",
    tone: "ok",
  });
  assert.deepEqual(
    plain(mod.deriveTailscaleSetupSteps(tailnetOn)).map((s) => s.state),
    ["done", "done", "done", "done"],
  );
  assert.equal(mod.activeRemoteAddress(tailnetOn), "https://home-pc.tail1234.ts.net");

  // 6. Public Funnel enabled.
  const funnelOn = makeStatus({
    tailscale: { serve_enabled: true, funnel_enabled: true, sharing_mode: "funnel" },
  });
  assert.deepEqual(plain(mod.remoteAccessOverallBadge(funnelOn)), {
    label: "Public link on",
    tone: "ok",
  });

  // 7. Sharing active after password was removed -> warning state on step 4.
  const unprotected = makeStatus({
    root: { owner_password_configured: false },
    tailscale: { serve_enabled: true, funnel_enabled: true, sharing_mode: "funnel" },
  });
  assert.equal(mod.deriveTailscaleSetupSteps(unprotected)[3].state, "warning");
});

test("TailscaleSetupSection renders plain-language heading and initial check state", () => {
  const remoteAccessMod = loadTs("./remoteAccess.ts");
  const iconStub = new Proxy(
    {},
    {
      get: () => () => null,
    },
  );
  const { default: TailscaleSetupSection } = loadTs(
    "./TailscaleSetupSection.tsx",
    {
      react: React,
      "react/jsx-runtime": jsxRuntime,
      "lucide-react": iconStub,
      "./remoteAccess": {
        ...remoteAccessMod,
        getRemoteAccessStatus: async () => makeStatus(),
      },
      "./ProblemMessage": loadTs("./ProblemMessage.tsx", {
        "react/jsx-runtime": jsxRuntime,
        "lucide-react": iconStub,
        "./problem": loadTs("./problem.ts"),
      }),
      "./problem": loadTs("./problem.ts"),
    },
  );

  const html = renderToStaticMarkup(
    React.createElement(TailscaleSetupSection, { ownerPasswordConfigured: true }),
  );
  assert.match(html, /Access from other devices &amp; external apps/);
  assert.match(html, /Check again/);
  assert.match(html, /Tailscale is a free app/);
});

test("a Tailscale error shows a plain sentence and keeps its own text for Details", () => {
  const mod = loadTs("./remoteAccess.ts");
  const failing = makeStatus({
    tailscale: { installed: true, state: "error", message: "tailscaled: backend error 0x2" },
  });
  const signin = plain(mod.deriveTailscaleSetupSteps(failing))[2];
  assert.equal(signin.detail, "Something went wrong with Tailscale. Click Check again.");
  assert.equal(signin.problemDetail, "tailscaled: backend error 0x2");
});
