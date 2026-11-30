import assert from "node:assert/strict";
import test from "node:test";
import { creationRequest, parsePendingCreation } from "./petCreation.ts";

test("old pending submissions keep their UUID and single-image behavior", () => {
  const pending = parsePendingCreation(JSON.stringify({ id: "old", prompt: "Fox" }));
  assert.equal(pending.reference_mode, "single_image");
  assert.equal(creationRequest(pending, " Fox ", "single_image", () => "new"), pending);
});

test("sheet submission retries retain mode and UUID after reopening", () => {
  const sheet = creationRequest(null, "Fox", "character_sheet", () => "sheet");
  const pending = parsePendingCreation(JSON.stringify(sheet));
  assert.equal(creationRequest(pending, "Fox", "character_sheet", () => "new"), pending);
  assert.equal(pending.id, "sheet");
  assert.equal(pending.reference_mode, "character_sheet");
  assert.equal(creationRequest(pending, "Fox", "single_image", () => "changed").id, "changed");
  assert.equal(creationRequest(pending, "Owl", "character_sheet", () => "owl").id, "owl");
});

test("template_strips submission retries retain mode and UUID after reopening", () => {
  const strips = creationRequest(null, "Fox", "template_strips", () => "strips");
  const pending = parsePendingCreation(JSON.stringify(strips));
  assert.equal(creationRequest(pending, "Fox", "template_strips", () => "new"), pending);
  assert.equal(pending.id, "strips");
  assert.equal(pending.reference_mode, "template_strips");
});

test("invalid saved modes are discarded", () => {
  for (const raw of [null, "{", '{"id":"old","prompt":"Fox","reference_mode":"unknown"}']) {
    assert.equal(parsePendingCreation(raw), null);
  }
});


test("only ready, generated pets with saved reference artwork can add expressions", async () => {
  const { canUpgradePet } = await import("./petCreation.ts");
  const job = { origin: "generated", status: "ready", manifest: { sprite_version: 2, base_asset_id: "base" } };
  assert.equal(canUpgradePet(job), true);
  assert.equal(canUpgradePet({ ...job, origin: "imported" }), false);
  assert.equal(canUpgradePet({ ...job, status: "running" }), false);
  assert.equal(canUpgradePet({ ...job, manifest: { ...job.manifest, sprite_version: 3 } }), false);
  assert.equal(canUpgradePet({ ...job, manifest: { ...job.manifest, base_asset_id: null } }), false);
});
