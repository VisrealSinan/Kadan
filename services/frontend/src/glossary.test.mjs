// Keeps retired words (the glossary's "Never" column) out of text people can see.
// It reads the UI source with the TypeScript parser and only checks text that reaches
// the screen: JSX text, visible attributes (title, aria-label, placeholder, …) and
// sentence-like strings. Identifiers, imports, comments, class names, comparisons and
// text that only shows under **Details** are not checked.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import ts from "typescript";

const SRC = fileURLToPath(new URL(".", import.meta.url));
const ROOTS = ["kadan", "server", "main.tsx"];

/** Retired words from the glossary, matched as whole words in any letter case. */
const RETIRED = [
  ["owner password", "Kadan password"],
  ["Kadan Server", "This computer / Another computer, or the computer's name"],
  ["settled|settle|un-settle", "Done / Mark done / Reopen"],
  ["snooze|snoozed|snoozing", "Later / Move to Later"],
  ["wake now", "Bring back now"],
  ["remind me later", "Move to Later"],
  ["heartbeat", "Automatic check-in"],
  ["tailnet", "My devices only"],
  ["public link", "My devices and apps I connect"],
  ["MCP", "connect an AI agent"],
  ["tokens?", "connection code"],
  ["connection key", "connection code"],
  ["harness|harnesses", "coding tool"],
  ["coding assistant", "coding tool"],
  ["threads?|work thread|coding thread", "task"],
  ["personas?", "Personality"],
  ["checkpoints?|LLM", "AI model"],
  ["revoke|revoked", "Disconnect"],
  ["full access|supervised", "Ask me before making changes"],
].map(([words, use]) => ({ pattern: new RegExp(`(^|[^\\p{L}\\p{N}-])(${words})(?![\\p{L}\\p{N}])`, "iu"), words, use }));

/**
 * Allowed exceptions. Keep this short and say why each one is fine.
 * Each entry is `file: [text that may contain a retired word]`.
 */
const ALLOWED = {
  // ChatGPT's own menu item, quoted word for word so people can find it there.
  "kadan/GroupChat.tsx": ["Add custom MCP server"],
  // T3 Code's own menu item, quoted word for word so people can find it there.
  "kadan/Plugins.tsx": ["Copy MCP URL"],
};

/** JSX attributes whose value people can see or hear. */
const VISIBLE_ATTRS = new Set([
  "title", "aria-label", "aria-description", "aria-valuetext", "placeholder", "alt", "label",
  "children", "message", "confirm", "busyLabel", "hint", "description", "heading", "sendLabel",
  "stopHint", "emptyLabel", "subtitle", "caption", "text", "status", "action", "notice",
]);
/** Object keys and JSX attributes that only show under Details, or never show. */
const HIDDEN_KEYS = new Set(["detail", "details", "className", "key", "id", "href", "to", "type", "name", "role", "value"]);
const HIDDEN_CALLS = new Set(["console", "Error", "TypeError", "api", "fetch", "require", "querySelector", "classList"]);

function files(entry) {
  const full = join(SRC, entry);
  if (entry.endsWith(".ts") || entry.endsWith(".tsx")) return [full];
  return readdirSync(full, { withFileTypes: true }).flatMap((item) => {
    const path = join(entry, item.name);
    if (item.isDirectory()) return files(path);
    if (!/\.tsx?$/.test(item.name) || /\.test\./.test(item.name) || /\.d\.ts$/.test(item.name)) return [];
    return [join(SRC, path)];
  });
}

function propName(node) {
  const name = node?.name;
  if (!name) return "";
  if (ts.isIdentifier(name) || ts.isStringLiteral(name)) return name.text;
  if (ts.isJsxNamespacedName?.(name)) return `${name.namespace.text}:${name.name.text}`;
  return "";
}

function callName(node) {
  let expr = node.expression;
  while (ts.isPropertyAccessExpression(expr)) {
    if (ts.isIdentifier(expr.expression) && HIDDEN_CALLS.has(expr.expression.text)) return expr.expression.text;
    expr = expr.name;
  }
  return ts.isIdentifier(expr) ? expr.text : "";
}

/** Where a string sits decides whether people can see it. */
function context(node) {
  let jsx = false;
  let argument = false;
  for (let child = node, parent = node.parent; parent; child = parent, parent = parent.parent) {
    if (ts.isCallExpression(parent) && parent.arguments.includes(child)) argument = true;
    if (ts.isImportDeclaration(parent) || ts.isExportDeclaration(parent) || ts.isLiteralTypeNode(parent)) return "hidden";
    if (ts.isTypeNode(parent) || ts.isCaseClause(parent) && parent.expression === child) return "hidden";
    if (ts.isElementAccessExpression(parent) && parent.argumentExpression === child) return "hidden";
    if (ts.isBinaryExpression(parent)) {
      const op = parent.operatorToken.kind;
      if ([ts.SyntaxKind.EqualsEqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsEqualsToken,
        ts.SyntaxKind.EqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsToken, ts.SyntaxKind.InKeyword].includes(op)) return "hidden";
    }
    if ((ts.isCallExpression(parent) || ts.isNewExpression(parent)) && parent.expression !== child) {
      const name = callName(parent);
      if (HIDDEN_CALLS.has(name) || /Error$/.test(name)) return "hidden";
      if (["includes", "startsWith", "endsWith", "test", "match", "replace", "split", "get", "has", "set", "getItem", "setItem", "removeItem"].includes(name)) return "hidden";
    }
    if (ts.isPropertyAssignment(parent)) {
      if (parent.name === child) return "hidden";
      if (HIDDEN_KEYS.has(propName(parent))) return "hidden";
    }
    if (ts.isJsxAttribute(parent)) {
      const name = propName(parent);
      if (VISIBLE_ATTRS.has(name)) return argument ? "loose" : "visible";
      if (HIDDEN_KEYS.has(name) || name.startsWith("data-") || !jsx) return "hidden";
    }
    // A string handed to a helper inside JSX may be an id ("snoozed"), so it has to read like text.
    if (ts.isJsxExpression(parent) && (ts.isJsxElement(parent.parent) || ts.isJsxFragment(parent.parent))) return argument ? "loose" : "visible";
    if (ts.isJsxElement(parent) || ts.isJsxSelfClosingElement(parent)) jsx = true;
    if (ts.isFunctionLike(parent) || ts.isSourceFile(parent)) return "loose";
  }
  return "loose";
}

/** A loose string (outside JSX) counts as text when it reads like a sentence or a label. */
function readsLikeText(text) {
  if (!/\p{L}/u.test(text)) return false;
  if (/^[a-z0-9_\-:./#?=&%*@ ]+$/.test(text) && !/[.…?!]$/.test(text.trim())) return false;
  return /\s/.test(text.trim()) || /^[A-Z][a-z]+[.…?!]?$/.test(text);
}

function visibleText(file) {
  const source = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true,
    file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const found = [];
  const add = (node, text) => {
    const line = source.getLineAndCharacterOfPosition(node.getStart()).line + 1;
    found.push({ line, text: text.replace(/\s+/g, " ").trim() });
  };
  const visit = (node) => {
    if (ts.isJsxText(node)) {
      if (node.text.trim()) add(node, node.text);
    } else if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node) || ts.isTemplateHead(node)
      || ts.isTemplateMiddle(node) || ts.isTemplateTail(node)) {
      const owner = ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node) ? node
        : ts.isTemplateHead(node) ? node.parent : node.parent.parent;
      const where = context(owner);
      if (where === "visible" || (where === "loose" && readsLikeText(owner.getText(source).slice(1, -1)))) add(node, node.text);
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

test("text people can see uses the glossary, not retired words", () => {
  const problems = [];
  for (const file of ROOTS.flatMap(files)) {
    const path = relative(SRC, file).split("\\").join("/");
    const allowed = ALLOWED[path] ?? [];
    for (const { line, text } of visibleText(file)) {
      for (const word of RETIRED) {
        if (!word.pattern.test(text)) continue;
        if (allowed.some((ok) => text.includes(ok))) continue;
        problems.push(`${path}:${line} "${text}" uses "${text.match(word.pattern)[2]}" (use: ${word.use})`);
      }
    }
  }
  assert.deepEqual(problems, [], `Retired words in visible text:\n${problems.join("\n")}`);
});

test("the scanner catches visible text and skips code", () => {
  const sample = join(SRC, "kadan", "__glossary_probe__.tsx");
  const code = `
    import { harness } from "./harness";
    // Snooze is a comment.
    const tone = mode === "tailnet" ? "ok" : "warn";
    const hint = "Move it to Later or snooze it.";
    export const View = () => <div className="work-pill settled" title="Revoke token">Kadan Server<p detail="MCP" /></div>;
  `;
  const source = ts.createSourceFile(sample, code, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const texts = [];
  const walk = (node) => {
    if (ts.isJsxText(node) && node.text.trim()) texts.push(node.text.trim());
    if (ts.isStringLiteral(node)) {
      const where = context(node);
      if (where === "visible" || (where === "loose" && readsLikeText(node.text))) texts.push(node.text);
    }
    ts.forEachChild(node, walk);
  };
  walk(source);
  assert.deepEqual(texts, ["Move it to Later or snooze it.", "Revoke token", "Kadan Server"]);
});

/** True when an element shows words: text, a `{value}`, or an image with alt text. */
function showsWords(node) {
  if (ts.isJsxText(node)) return node.text.trim() !== "";
  if (ts.isJsxExpression(node)) return Boolean(node.expression);
  if (ts.isJsxSelfClosingElement(node)) return node.tagName.getText() === "img" && attributes(node).has("alt");
  if (ts.isJsxElement(node) || ts.isJsxFragment(node)) return node.children.some(showsWords);
  return false;
}

function attributes(node) {
  const opening = ts.isJsxElement(node) ? node.openingElement : node;
  return new Set(opening.attributes.properties.filter(ts.isJsxAttribute).map((attr) => propName(attr)));
}

test("icon-only buttons have a tooltip and an accessible name", () => {
  const problems = [];
  for (const file of ROOTS.flatMap(files).filter((path) => path.endsWith(".tsx"))) {
    const path = relative(SRC, file).split("\\").join("/");
    const source = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
    const visit = (node) => {
      const tag = ts.isJsxElement(node) ? node.openingElement.tagName.getText()
        : ts.isJsxSelfClosingElement(node) ? node.tagName.getText() : "";
      if (tag === "button" || tag === "Button") {
        const attrs = attributes(node);
        // The dimmed backdrop behind the open menu: it can't be focused, and a tooltip
        // would follow the pointer across the whole screen. It keeps its aria-label.
        if (node.getText().includes('className="scrim"') && attrs.has("aria-label")) return;
        const iconOnly = ts.isJsxSelfClosingElement(node) ? !attrs.has("children") : !node.children.some(showsWords);
        if (iconOnly && !(attrs.has("aria-label") && attrs.has("title"))) {
          problems.push(`${path}:${source.getLineAndCharacterOfPosition(node.getStart()).line + 1}`);
        }
      }
      ts.forEachChild(node, visit);
    };
    visit(source);
  }
  assert.deepEqual(problems, [], `Icon-only buttons need both aria-label and title:\n${problems.join("\n")}`);
});
