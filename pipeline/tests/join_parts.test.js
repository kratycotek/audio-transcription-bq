const assert = require("node:assert");
const { test } = require("node:test");
const { joinParts, source } = require("../dataform/includes/join_parts.js");

test("words heard by both parts are written once", () => {
  const left = "Speaker 1: Hello there.\nSpeaker 2: Hi, I am calling about my car insurance";
  const right = "Speaker 2: calling about my car insurance policy.\nSpeaker 1: Sure.";
  assert.equal(joinParts([left, right], 10),
    "Speaker 1: Hello there.\nSpeaker 2: Hi, I am calling about my car insurance policy.\nSpeaker 1: Sure.");
});

test("speakers keep their numbers when a part numbers them the other way round", () => {
  const left = "Speaker 1: Good morning.\nSpeaker 2: I need help with my bill";
  const right = "Speaker 1: need help with my bill please.\nSpeaker 2: Of course.";
  assert.equal(joinParts([left, right], 10),
    "Speaker 1: Good morning.\nSpeaker 2: I need help with my bill please.\nSpeaker 1: Of course.");
});

test("a badly heard word at the edge of a cut does not stay", () => {
  const joined = joinParts(["Speaker 1: we will send the new card to your adder", "Speaker 1: sent the new card to your address today."], 10);
  assert.equal(joined, "Speaker 1: we will send the new card to your address today.");
});

test("nothing is dropped when the parts share too little", () => {
  assert.equal(joinParts(["Speaker 1: one two", "Speaker 1: three four"], 10), "Speaker 1: one two\nSpeaker 1: three four");
});

test("without an overlap nothing is matched", () => {
  assert.equal(joinParts(["Speaker 1: yes yes yes", "Speaker 1: yes yes yes"], 0), "Speaker 1: yes yes yes\nSpeaker 1: yes yes yes");
});

test("a new speaker gets a new number", () => {
  const joined = joinParts(["Speaker 1: a b\nSpeaker 2: please hold the line now", "Speaker 1: hold the line now\nSpeaker 2: ok\nSpeaker 3: hello"], 10);
  assert.equal(joined, "Speaker 1: a b\nSpeaker 2: please hold the line now\nSpeaker 1: ok\nSpeaker 3: hello");
});

test("other alphabets, plain text, one part and an empty part", () => {
  assert.equal(joinParts(["Speaker 1: नमस्ते आप कैसे हैं आज", "Speaker 1: आप कैसे हैं आज सब ठीक"], 10), "Speaker 1: नमस्ते आप कैसे हैं आज सब ठीक");
  assert.equal(joinParts(["no labels here at all", "labels here at all today"], 10), "no labels here at all today");
  assert.equal(joinParts(["Speaker 1: only."], 10), "Speaker 1: only.");
  assert.equal(joinParts(["Speaker 1: some words.", ""], 10), "Speaker 1: some words.");
});

test("BigQuery gets the same functions", () => {
  assert.equal(new Function(`${source}\nreturn joinParts(["a b c d", "b c d e"], 10);`)(), "a b c d e");
  assert.ok(!source.includes('"""'));
});

test("times are kept, also when a turn is cut in the middle", () => {
  const left = "[00:00:05] Speaker 1: Hello there.\n[00:09:50] Speaker 2: I am calling about my car insur";
  const right = "[00:09:51] Speaker 1: calling about my car insurance policy.\n[00:10:01] [music]\n[00:10:09] Speaker 2: Sure.";
  assert.equal(joinParts([left, right], 10),
    "[00:00:05] Speaker 1: Hello there.\n[00:09:50] Speaker 2: I am calling about my car insurance policy.\n[00:10:01] [music]\n[00:10:09] Speaker 1: Sure.");
});

test("a doubtful part is joined like any other, below its note", () => {
  const note = "[CHECK 00:09:50 to 00:19:20: some speech may be missing from this part]";
  const right = `${note}\n[00:09:41] Speaker 2: please stay on the line now.`;
  assert.equal(joinParts(["[00:09:40] Speaker 1: please stay on the line", right], 10),
    `[00:09:40] Speaker 1: please stay\n${note}\n[00:09:41] Speaker 1: on the line now.`);
  assert.equal(joinParts([right], 10), right);
});

test("nothing is matched across a missing part", () => {
  const gap = "[MISSING 00:09:50 to 00:19:20: this part could not be transcribed]";
  const parts = ["[00:09:40] Speaker 1: please stay on the line", gap, "[00:19:21] Speaker 2: please stay on the line"];
  assert.equal(joinParts(parts, 10), parts.join("\n"));
  assert.equal(joinParts([gap, parts[2]], 10), `${gap}\n${parts[2]}`);
  assert.equal(joinParts([gap], 10), gap);
});

test("a hold message that plays again is not taken for the one before it", () => {
  const hold = "We're sorry, all our agents are busy. Please stay on the line.";
  const left = `[00:06:36] Speaker 2: ${hold}\n[00:06:56] Speaker 2: [music]`;
  const right = `[00:07:21] Speaker 1: [music]\n[00:07:58] Speaker 2: ${hold}\n[00:08:19] Speaker 1: [music]`;
  const joined = joinParts([left, right], 10);
  assert.equal(joined.split("agents are busy").length - 1, 2);
  assert.match(joined, /\[00:07:58\]/);
});
