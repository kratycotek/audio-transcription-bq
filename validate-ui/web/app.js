const $ = (id) => document.getElementById(id);
const audio = $("audio");
let calls = [];
let open = null; // the call on screen
let rows = []; // [{line, element}] of its lines that have a time

const clock = (seconds) => new Date(seconds * 1000).toISOString().slice(seconds < 3600 ? 14 : 11, 19);
// A note that isn't sent yet survives a reload.
const draft = (call) => `note ${call.file_name} ${call.saved_at}`;

function show(text) {
  $("message").textContent = text;
  $("message").hidden = !text;
}

async function ask(address, options) {
  const answer = await fetch(address, options).catch(() => null);
  if (!answer) throw new Error("The page can't reach its program. Start `just validate-ui` again.");
  if (answer.ok) return answer.status === 204 ? null : answer.json();
  const { detail } = await answer.json().catch(() => ({}));
  throw new Error(typeof detail === "string" ? detail : `Something went wrong (${answer.status}). The terminal has more details.`);
}

function element(tag, text, className = "") {
  const made = document.createElement(tag);
  made.textContent = text;
  made.className = className;
  return made;
}

function listCalls() {
  const done = calls.filter((call) => call.verdict).length;
  $("progress").textContent = calls.length ? `${done} of ${calls.length} done` : "No transcripts with times yet";
  $("calls").replaceChildren(...calls.map((call) => {
    const button = element("button", call.file_name);
    button.append(element("small", `${clock(call.seconds)} · ${call.verdict ?? (call.earlier_verdict ? "changed, check again" : "not validated")}`, call.verdict ?? ""));
    if (call.problems) button.append(element("small", `Checks found: ${call.problems}`, "problem"));
    button.setAttribute("aria-current", call === open);
    button.onclick = () => openCall(call);
    return button;
  }));
}

function flag(row) {
  const mark = `[${clock(row.line.second)}] `;
  const lines = $("note").value.split("\n");
  if (!lines.some((line) => line.startsWith(mark.trim()))) {
    $("note").value = [...lines.filter((line) => line.trim()), mark].join("\n");
    noteChanged();
  }
  $("note").focus();
}

function noteChanged() {
  localStorage.setItem(draft(open), $("note").value);
  for (const { line, element } of rows) element.classList.toggle("flagged", $("note").value.includes(`[${clock(line.second)}]`));
  $("reject").disabled = !$("note").value.trim();
}

function drawLine(line) {
  if (line.second === null) return element("li", line.text, "ours");
  const item = element("li", "");
  const button = element("button", "⚑");
  button.title = "This line is wrong";
  button.setAttribute("aria-label", `Flag the line at ${clock(line.second)}`);
  item.append(element("time", clock(line.second)), element("span", line.speaker ? `Speaker ${line.speaker}` : "", "speaker"), element("span", line.text), button);
  const row = { line, element: item };
  rows.push(row);
  item.onclick = () => { audio.currentTime = line.second; audio.play(); };
  button.onclick = (event) => { event.stopPropagation(); flag(row); };
  return item;
}

function openCall(call) {
  open = call;
  rows = [];
  show("");
  $("call").hidden = false;
  $("name").textContent = call.file_name;
  $("hint").textContent = call.problems ? `Our checks found: ${call.problems}. Listen for that first.` : "Our checks found no problem. They can't tell if the words are right.";
  $("hint").className = call.problems ? "problem" : "";
  $("summary").textContent = `Summary by Gemini: ${call.summary ?? "none"}`;
  $("lines").replaceChildren(...call.lines.map(drawLine));
  $("lines").scrollTop = 0;
  $("note").value = localStorage.getItem(draft(call)) ?? call.note ?? "";
  $("saved").textContent = call.verdict ? `${call.verdict} by ${call.decided_by}. You can change it.` : "";
  $("earlier").hidden = !call.earlier_verdict;
  $("earlier-title").textContent = `The transcript has changed since ${call.earlier_by} ${call.earlier_verdict} it. Check which of these notes still apply:`;
  $("earlier-note").textContent = call.earlier_note ?? "No notes";
  $("use-earlier").hidden = !call.earlier_note;
  audio.src = `/api/recording?${new URLSearchParams({ file_name: call.file_name })}`;
  audio.playbackRate = audio.defaultPlaybackRate = Number($("speed").value);
  noteChanged();
  listCalls();
}

const currentRow = () => rows.findLast(({ line }) => line.second <= audio.currentTime + 0.2);

function followAudio() {
  const now = currentRow();
  if (!now || now.element.classList.contains("now")) return;
  rows.forEach(({ element }) => element.classList.remove("now"));
  now.element.classList.add("now");
  if ($("follow").checked) now.element.scrollIntoView({ block: "center" });
}

async function decide(verdict) {
  const call = open;
  const note = $("note").value.trim();
  $("approve").disabled = $("reject").disabled = true;
  $("saved").textContent = "Saving…";
  try {
    await ask("/api/decisions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file_name: call.file_name, saved_at: call.saved_at, verdict, note }),
    });
    Object.assign(call, { verdict, note, decided_by: "you" });
    localStorage.removeItem(draft(call));
    call.earlier_verdict = null;
    if (open === call) {
      $("saved").textContent = `Saved: ${verdict}`;
      $("earlier").hidden = true;
    }
  } catch (error) {
    show(error.message);
    if (open === call) $("saved").textContent = "Not saved";
  }
  $("approve").disabled = false;
  $("reject").disabled = !$("note").value.trim();
  listCalls();
}

$("approve").onclick = () => decide("approved");
$("reject").onclick = () => decide("rejected");
$("note").oninput = noteChanged;
$("use-earlier").onclick = () => {
  $("note").value = [$("note").value.trim(), open.earlier_note].filter(Boolean).join("\n");
  noteChanged();
  $("note").focus();
};
$("speed").onchange = () => { audio.playbackRate = audio.defaultPlaybackRate = Number($("speed").value); };
audio.ontimeupdate = followAudio;
audio.onerror = () => show("The recording can't be played. Your account may not have access to the bucket.");

document.onkeydown = (event) => {
  if (!open || event.ctrlKey || event.metaKey || event.altKey || event.target.closest("textarea, select, button, input, summary, audio")) return;
  const actions = {
    " ": () => (audio.paused ? audio.play() : audio.pause()),
    ArrowLeft: () => { audio.currentTime -= 5; },
    ArrowRight: () => { audio.currentTime += 5; },
    f: () => currentRow() && flag(currentRow()),
  };
  if (!actions[event.key]) return;
  event.preventDefault();
  actions[event.key]();
};

try {
  calls = await ask("/api/calls");
  // First what isn't done, and in there what our checks noticed.
  calls.sort((a, b) => Boolean(a.verdict) - Boolean(b.verdict) || Boolean(b.problems) - Boolean(a.problems) || a.seconds - b.seconds);
  if (calls.length) openCall(calls[0]);
  else listCalls();
} catch (error) {
  $("progress").textContent = "";
  show(error.message);
}
