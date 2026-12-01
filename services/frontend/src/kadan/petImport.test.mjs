import assert from "node:assert/strict";
import { test } from "node:test";
import { atlasVersion, normalizePath, parsePetJson, resolvePetPackage } from "./petImport.ts";

const files = (entries) => Object.entries(entries).map(([path, text]) => ({ file: { path, text }, path }));
const read = async (file) => file.text;
const paths = (result) => result.files.map((file) => file.path);

test("a zip is sent on its own", async () => {
  const result = await resolvePetPackage(files({ "expressive-fox.zip": "" }), read);
  assert.equal(result.kind, "zip");
  assert.deepEqual(paths(result), ["expressive-fox.zip"]);
  const mixed = await resolvePetPackage(files({ "expressive-fox.zip": "", "pet.json": "{}" }), read);
  assert.equal(mixed.kind, "error");
});

test("a dropped folder follows pet.json to its spritesheet and skips extras", async () => {
  const result = await resolvePetPackage(
    files({
      "fox/pet.json": JSON.stringify({ spriteVersionNumber: 3, displayName: "Copper Fox", description: "Small", spritesheetPath: "art/sheet.png" }),
      "fox/art/sheet.png": "",
      "fox/preview.png": "",
      "fox/.DS_Store": "",
    }),
    read,
  );
  assert.equal(result.kind, "files");
  assert.deepEqual(paths(result), ["fox/pet.json", "fox/art/sheet.png"]);
  assert.equal(result.info.displayName, "Copper Fox");
  assert.equal(result.info.spriteVersionNumber, 3);
});

test("loose files match the spritesheet by name", async () => {
  const result = await resolvePetPackage(
    files({ "pet.json": JSON.stringify({ id: "ember" }), "spritesheet.webp": "", "notes.png": "" }),
    read,
  );
  assert.deepEqual(paths(result), ["pet.json", "spritesheet.webp"]);
  assert.equal(result.info.displayName, "ember");
});

test("a folder must contain the declared sheet, even with only one other image", async () => {
  const result = await resolvePetPackage(files({
    "fox/pet.json": JSON.stringify({ spritesheetPath: "art/sheet.png" }),
    "fox/preview.png": "",
  }), read);
  assert.equal(result.kind, "error");
  assert.match(result.detail, /Include art\/sheet\.png/);
});

test("a same-name sheet in another folder cannot replace the declared sheet", async () => {
  for (const manifest of ["fox/pet.json", "pet.json"]) {
    const result = await resolvePetPackage(files({
      [manifest]: JSON.stringify({ spritesheetPath: "art/sheet.png" }),
      "other/sheet.png": "",
      "preview.png": "",
    }), read);
    assert.equal(result.kind, "error");
    assert.match(result.detail, /Include art\/sheet\.png/);
  }
});

test("loose files can follow a nested manifest path by basename", async () => {
  const result = await resolvePetPackage(files({
    "pet.json": JSON.stringify({ spritesheetPath: "art/sheet.png" }),
    "sheet.png": "",
    "preview.png": "",
  }), read);
  assert.equal(result.kind, "files");
  assert.deepEqual(paths(result), ["pet.json", "sheet.png"]);
});

test("loose files still require the declared sheet name", async () => {
  const result = await resolvePetPackage(files({
    "pet.json": JSON.stringify({ spritesheetPath: "sheet.png" }),
    "preview.png": "",
  }), read);
  assert.equal(result.kind, "error");
  assert.match(result.detail, /Include .*sheet\.png/);
});

test("a lone spritesheet is enough", async () => {
  const result = await resolvePetPackage(files({ "ember.webp": "" }), read);
  assert.deepEqual(paths(result), ["ember.webp"]);
  assert.equal(result.manifest, null);
});

test("ambiguous or incomplete selections explain what is missing", async () => {
  for (const [entries, message] of [
    [{ "a.png": "", "b.png": "" }, /choose only the pet image/],
    [{ "pet.json": "{}" }, /Include spritesheet\.webp/],
    [{ "pet.json": "{", "s.webp": "" }, /Can.t read pet\.json/],
    [{ "a/pet.json": "{}", "b/pet.json": "{}", "a/spritesheet.webp": "" }, /more than one pet/],
  ]) {
    const result = await resolvePetPackage(files(entries), read);
    assert.equal(result.kind, "error");
    assert.match(result.detail, message);
  }
});

test("paths cannot escape the chosen folder", () => {
  assert.equal(normalizePath("fox/./art/../sheet.webp"), "fox/sheet.webp");
  assert.equal(normalizePath("../sheet.webp"), null);
  assert.equal(parsePetJson("[]"), null);
});

test("atlas version follows Codex dimensions", () => {
  assert.equal(atlasVersion(1536, 1872), 1);
  assert.equal(atlasVersion(1536, 2288), 2);
  assert.equal(atlasVersion(1536, 6032), 3);
  assert.equal(atlasVersion(1024, 2288), null);
});
