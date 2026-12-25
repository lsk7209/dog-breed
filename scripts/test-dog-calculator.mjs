import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../cost/calculator/index.html", import.meta.url), "utf8");
const script = html.match(/<script>\s*\(function\(\)\{[\s\S]*?<\/script>/)?.[0].replace(/^<script>|<\/script>$/g, "");
assert.ok(script);
const nodes = new Map();
const element = () => ({ value: "", textContent: "", hidden: false, style: {}, events: {}, appendChild() {}, setAttribute() {}, getAttribute() { return "flat"; }, addEventListener(k, cb) { this.events[k] = cb; }});
for (const match of html.matchAll(/\bid="([^"]+)"/g)) nodes.set(match[1], element());
vm.runInNewContext(script, { document: { getElementById: id => nodes.get(id), createElement: element }});
for (const [id, value] of Object.entries({ food: 60, vet: 25, other: 15, acquire: 200, setup: 150 })) nodes.get(id).value = value;
nodes.get("calc-form").events.input();
for (const [id, expected] of Object.entries({ "out-monthly": "$100", "out-yearly": "$1,200", "out-onetime": "$350", "out-first": "$1,550" })) {
  assert.equal(nodes.get(id).textContent, expected);
}
assert.match(html, /\$1,850/);
assert.match(html, /emergency reserve/);
assert.match(html, /Put monthly pet rent and annual renewals in Other recurring/);
console.log("First-year, recurring and one-time totals passed; reserve stays separate.");

assert.match(html, /<label for="food">[^<]+<span class="calc-hint">[^<]+price ÷ days it lasts × 30\.4[^<]+\$61\/month\./);
assert.match(html, /<input id="food"[^>]+placeholder="0">/);
assert.doesNotMatch(html, /<input id="food"[^>]+\bvalue=/);
assert.match(html, /annual license renewal ÷ 12/);
assert.match(html, /A refundable deposit is cash needed upfront, not necessarily a final cost/);
for (const id of ["food", "vet", "other", "acquire", "setup"]) nodes.get(id).value = "";
nodes.get("food").value = Math.round(60 / 30 * 30.4);
nodes.get("calc-form").events.input();
assert.equal(nodes.get("out-monthly").textContent, "$61");
assert.equal(nodes.get("out-yearly").textContent, "$732");
console.log("Monthly food example matches the annual budget.");
