// Texts written by a teammate never become part of the page (frontend/js/setup.js).
import assert from "node:assert/strict";
import { element } from "./lib/page.mjs";
const { api } = await import("../../frontend/js/api.js");
const { SetupForm } = await import("../../frontend/js/setup.js");

const evil = `"><img src=x onerror=alert(1)>`;
const session = { id: "2026-12-12_14-18-58", setup: { name: evil, notes: evil, dcf: evil, crown: 72 } };
api.sessions = async () => ({ sessions: [session] });
api.setups = async () => ({ setups: [{ dcf: evil, sessions: 1 }] });
const made = [];
document.createElement = () => { const el = element(); made.push(el); return el; };
document.body.appendChild = () => {};
const form = new SetupForm({ toast() {}, onSaved() {} });
await form.open(session.id, {});
const html = [form.el, form.root, ...made].filter(Boolean).map((el) => el.innerHTML).join("");
assert.ok(html.includes('name="dcf"'), "the form was drawn");
assert.ok(!html.includes("<img"), "text of a teammate inside the page");
assert.ok(html.includes("&quot;&gt;&lt;img"));
console.log("ok");
