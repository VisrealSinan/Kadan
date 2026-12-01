import assert from "node:assert/strict";
import { test } from "node:test";
import { applyFormat, insertLink, normalizeLink } from "./pageFormat.ts";

test("bold wraps the selection and unwraps it again", () => {
  const on = applyFormat("say hello now", 4, 9, "bold");
  assert.deepEqual(on, { text: "say **hello** now", start: 6, end: 11 });
  assert.deepEqual(applyFormat(on.text, on.start, on.end, "bold"), { text: "say hello now", start: 4, end: 9 });
  assert.deepEqual(applyFormat("say **hello** now", 4, 13, "bold"), { text: "say hello now", start: 4, end: 9 });
});

test("bold keeps spaces outside and leaves the cursor inside when nothing is selected", () => {
  assert.equal(applyFormat("say hello now", 3, 10, "bold").text, "say **hello** now");
  assert.deepEqual(applyFormat("ab", 1, 1, "bold"), { text: "a****b", start: 3, end: 3 });
});

test("heading and list change whole lines and toggle off", () => {
  const heading = applyFormat("Intro\nbody", 2, 2, "heading");
  assert.deepEqual(heading, { text: "## Intro\nbody", start: 5, end: 5 });
  assert.equal(applyFormat(heading.text, 4, 4, "heading").text, "Intro\nbody");
  assert.equal(applyFormat("# Big", 0, 0, "heading").text, "## Big");
  const list = applyFormat("one\n\ntwo\n", 0, 9, "list");
  assert.deepEqual(list, { text: "- one\n\n- two\n", start: 0, end: 12 });
  assert.equal(applyFormat(list.text, 0, 12, "list").text, "one\n\ntwo\n");
  assert.equal(applyFormat("", 0, 0, "list").text, "- ");
});

test("links use the selection or the address itself", () => {
  assert.equal(normalizeLink(" example.com "), "https://example.com");
  assert.equal(normalizeLink("mailto:a@b.c"), "mailto:a@b.c");
  assert.equal(normalizeLink(""), "");
  assert.deepEqual(insertLink("see docs", 4, 8, "example.com"), { text: "see [docs](https://example.com)", start: 31, end: 31 });
  assert.equal(insertLink("", 0, 0, "https://a.b/x y").text, "[https://a.b/x y](https://a.b/x%20y)");
  assert.equal(insertLink("", 0, 0, "a.b/(x)").text, "[https://a.b/(x)](https://a.b/%28x%29)");
  assert.equal(insertLink("x", 1, 1, "a.b", "Site").text, "x[Site](https://a.b)");
});
