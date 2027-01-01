// Joins transcripts whose sounds overlap. BigQuery runs these functions, and tests/join_parts.test.js tests them.

// Everything except letters and digits. BigQuery's JavaScript has no \p{L}, so this lists the punctuation.
const PUNCTUATION = /[!-/:-@[-`{-~\u00a1-\u00bf\u0964\u0965\u2010-\u203a\u3000-\u303f\uff01-\uff0f]/g;

// Lines such as "[00:02:15] Speaker 1: hello there" as a list of words that remember their speaker and time.
// The time and the speaker can both be missing.
function readWords(transcript) {
  const words = [];
  for (const line of transcript.split("\n")) {
    // Notes written by finished_parts: in place of a part that failed, or above a part that may lack some speech.
    const missing = line.startsWith("[MISSING ");
    const check = line.startsWith("[CHECK ");
    const label = line.match(/^\s*(\[[\d:]+\])?\s*(?:Speaker (\d+)\s*:)?\s*/i);
    const time = label[1] || null;
    const speaker = label[2] ? Number(label[2]) : null;
    const spoken = line.slice(label[0].length).split(/\s+/).filter(Boolean);
    spoken.forEach((text, i) =>
      words.push({ text, time, speaker, missing, check, startsLine: i === 0, plain: text.toLowerCase().replace(PUNCTUATION, "") }));
  }
  return words;
}

// The longest phrase both lists share, as {left, right, size}.
function longestShared(left, right) {
  let best = { left: 0, right: 0, size: 0 };
  let above = new Array(right.length + 1).fill(0);
  left.forEach((word, i) => {
    const row = new Array(right.length + 1).fill(0);
    right.forEach((other, j) => {
      if (word.plain && word.plain === other.plain) row[j + 1] = above[j] + 1;
      if (row[j + 1] > best.size) best = { left: i + 1 - row[j + 1], right: j + 1 - row[j + 1], size: row[j + 1] };
    });
    above = row;
  });
  return best;
}

// Every word both lists have in the same order, as [left word, right word]. Other words may come between them.
function sharedWords(left, right) {
  const same = (i, j) => left[i].plain && left[i].plain === right[j].plain;
  // most[i][j]: how many words can still be paired from left[i] and right[j] on.
  const most = Array.from({ length: left.length + 1 }, () => new Array(right.length + 1).fill(0));
  for (let i = left.length - 1; i >= 0; i--) {
    for (let j = right.length - 1; j >= 0; j--) {
      most[i][j] = same(i, j) ? most[i + 1][j + 1] + 1 : Math.max(most[i + 1][j], most[i][j + 1]);
    }
  }
  const pairs = [];
  let [i, j] = [0, 0];
  while (i < left.length && j < right.length) {
    if (same(i, j)) pairs.push([left[i++], right[j++]]);
    else if (most[i + 1][j] >= most[i][j + 1]) i++;
    else j++;
  }
  return pairs;
}

// Which speaker on the left each speaker on the right is, from all the words both parts heard.
// The longest shared phrase isn't enough: often only one person says it.
function matchSpeakers(left, right, tail, head) {
  const votes = {};
  for (const [before, after] of sharedWords(tail, head)) {
    const pair = [after.speaker, before.speaker];
    if (pair[0] !== null && pair[1] !== null) votes[pair] = (votes[pair] || 0) + 1;
  }
  const same = new Map();
  const taken = new Set();
  for (const pair of Object.keys(votes).sort((a, b) => votes[b] - votes[a])) {
    const [from, to] = pair.split(",").map(Number);
    if (!same.has(from) && !taken.has(to)) {
      same.set(from, to);
      taken.add(to);
    }
  }
  const known = [...new Set(left.map((word) => word.speaker))].filter((s) => s !== null).sort((a, b) => a - b);
  for (const speaker of [...new Set(right.map((word) => word.speaker))].filter((s) => s !== null)) {
    if (same.has(speaker)) continue;
    // Keep the same number if it is free, then any other known speaker, then a new number.
    const free = known.filter((s) => !taken.has(s));
    const next = !taken.has(speaker) ? speaker : free.length ? free[0] : Math.max(...known, ...taken) + 1;
    same.set(speaker, next);
    taken.add(next);
  }
  return same;
}

// "[00:02:15]" in seconds, or null.
function toSeconds(time) {
  return time && time.slice(1, -1).split(":").reduce((sum, piece) => sum * 60 + Number(piece), 0);
}

// Leaves out the lines that were over before the right part began. Without this, a hold message that plays again and
// again is taken for the one before it, and one of them is lost. Gemini's times can be a few seconds off.
function onlyOverlap(tail, right) {
  const starts = right.map((word) => toSeconds(word.time)).filter((second) => second !== null);
  if (!starts.length) return tail;
  let from = 0;
  tail.forEach((word, i) => {
    const second = toSeconds(word.time);
    if (i > 0 && word.startsLine && second !== null && second + 5 <= starts[0]) from = i;
  });
  return tail.slice(from);
}

function joinTwo(left, rightWithNote, overlap) {
  const note = rightWithNote.filter((word) => word.check);
  const right = rightWithNote.filter((word) => !word.check);
  // Nothing overlaps a missing part.
  const besideGap = [left[left.length - 1], right[0]].some((word) => word && word.missing);
  const overlapSeconds = besideGap ? 0 : overlap;
  const limit = Math.ceil(overlapSeconds * 5) + 10; // people say at most about 5 words a second
  const nearEnd = overlapSeconds > 0 ? left.slice(-limit) : [];
  const tail = onlyOverlap(nearEnd, right);
  const head = overlapSeconds > 0 ? right.slice(0, limit) : [];
  let shared = longestShared(tail, head);
  if (shared.size < 3) shared = { left: tail.length, right: 0, size: 0 }; // too little to trust: keep everything
  // Voices are matched on more words than the overlap, because those few often come from one person.
  const same = matchSpeakers(left, right, nearEnd, head);
  const half = Math.floor(shared.size / 2);
  const before = left.slice(0, left.length - tail.length + shared.left + half);
  const after = right.slice(shared.right + half)
    .map((word) => ({ ...word, speaker: word.speaker === null ? null : same.get(word.speaker) }));
  return before.concat(note, after);
}

function writeLines(words) {
  const lines = [];
  words.forEach((word, i) => {
    const newSpeaker = i > 0 && words[i - 1].speaker !== word.speaker;
    if (i === 0 || word.startsLine || newSpeaker) {
      lines.push((word.time ? `${word.time} ` : "") + (word.speaker === null ? "" : `Speaker ${word.speaker}: `) + word.text);
    } else {
      lines[lines.length - 1] += ` ${word.text}`;
    }
  });
  return lines.join("\n");
}

function joinParts(parts, overlapSeconds) {
  return writeLines(parts.map(readWords).reduce((left, right) => joinTwo(left, right, overlapSeconds)));
}

const functions = [readWords, longestShared, sharedWords, matchSpeakers, toSeconds, onlyOverlap, joinTwo, writeLines, joinParts];
module.exports = { joinParts, source: `const PUNCTUATION = ${PUNCTUATION};\n${functions.map(String).join("\n")}` };
