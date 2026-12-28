const fs = require("node:fs");
const assert = require("node:assert/strict");
const { test } = require("node:test");

const source = fs.readFileSync("studio/static/app.js", "utf8");

function sliceBetween(startMarker, endMarker) {
  const start = source.indexOf(startMarker);
  const end = source.indexOf(endMarker, start);
  assert.ok(start >= 0 && end > start, startMarker);
  return source.slice(start, end);
}

test("Director chat sends the current UI language on every turn", () => {
  const body = sliceBetween("async function directorChatRequest", "async function directorSend");
  assert.match(body, /ui_lang:\s*uiLang\(\)/);
  assert.match(body, /\/api\/director\/chat\/stream/);
  assert.match(body, /\/api\/director\/chat/);
});

test("Music analyze, bible generate and cinema director send the UI language", () => {
  for (const marker of ["/api/music/analyze", "/api/director/bible/generate", "/api/cinema/director"]) {
    const start = source.indexOf(marker);
    assert.ok(start >= 0, marker);
    assert.match(source.slice(start, start + 900), /ui_lang:\s*uiLang\(\)/, marker);
  }
});
