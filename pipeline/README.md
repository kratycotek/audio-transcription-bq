# Audio transcription in BigQuery

Turns call recordings (MP4) in a bucket into transcripts in a table. Everything runs inside BigQuery: no Cloud Run, no
Docker, no Cloud Workflows. [Dataform](https://cloud.google.com/dataform) keeps the SQL in files and deploys it.

[PROMPTS.md](PROMPTS.md) shows how the prompt was chosen.

## How it works

1. **New files.** `measure_new` lists the bucket. A recording it has already seen (same MD5, any name) is skipped.
2. **Length.** `measure_recording`, a Python function that BigQuery runs, reads the length and how much of it is speech.
3. **Parts.** A view, `part_status`, cuts longer calls into equal parts of 10 minutes or less. Each part starts 10 seconds
   before the last one ended.
4. **Gemini.** `transcribe_waiting` sends all waiting parts in one query. Each part is a section of the original MP4. Gemini
   returns a list of turns, each with a start time, a speaker and the words. The prompt is for English calls.
5. **Checks.** Every answer is checked (refused, cut off, repeated, too short, stopped early). Some failures are tried again, up to 4 times
   for each part. The rest go into the table `rejected`.
6. **Join.** `save_results` finds the words both parts heard, joins there, and gives each speaker one number for the whole call,
   using every word both parts heard.
   `results` has the text without times (`transcript`) and with them (`timed_transcript`).

## Commands

You need [just](https://just.systems), Node, [uv](https://docs.astral.sh/uv/), the `bq` command and
`gcloud auth application-default login`.

| Command | What it does | Cost |
|---|---|---|
| `just setup` | Installs the tools into this folder | free |
| `just deploy` | Creates or updates everything in BigQuery | under a cent |
| `just run test.mp4` | Transcribes new files whose name matches | about $0.0009 for each minute of audio |
| `just status` | Shows every part: done, waiting or rejected | free |
| `just rejected` | Shows what is rejected now and why | free |
| `just validate test.mp4` | **Automatic:** our SQL checks look at saved transcripts, by file name or by `run_id` | free |
| `just validate-ui` | Opens the page for listening to calls and approving or rejecting them | free |
| `just approve test.mp4` | **You listened to it:** the transcript is good | free |
| `just reject test.mp4 "wrong names"` | **You listened to it:** the transcript is not usable, and why | free |
| `just validations` | Shows all validations so far | free |
| `just missing` | Shows the pieces missing from saved transcripts | free |
| `just failed-tries` | Shows every failed try: the filter or problem, the prompt used and what happened next | free |
| `just retry test.mp4` | Lets rejected parts be tried again; finished parts are kept | free until the next `run` |
| `just run-costs` | Shows what each run cost, split into its pieces | free |
| `just request-costs <run_id>` | Shows the same split for every request of one run | free |
| `just costs` | Shows what each recording cost | free |
| `just settings` | Shows the settings and prompts in use | free |
| `just check` | Runs all checks and tests | free |

`just deploy gs://bucket/folder` reads from another place, which is useful for tests.

## What must exist first

- The bucket with the recordings. Its address is `source` in `dataform/workflow_settings.yaml`, next to the project and connection.
- A BigQuery connection called `audio_connection` in `US`. Its service account needs Storage Object Viewer on the bucket and
  Vertex AI User on the project.
- The dataset `audio_transcription`, with a table `call_manifest` (`file_name STRING, contact_id STRING, call_date DATE`; it
  can be empty) and the model:

```sql
CREATE MODEL audio_transcription.gemini_3_5_flash_lite
REMOTE WITH CONNECTION `us.audio_connection`
OPTIONS (endpoint = 'gemini-3.5-flash-lite');
```

`just deploy` makes everything else, in the dataset `audio_transcription_bq`.

## Settings

Settings are plain SQL, in three files in `dataform/definitions/settings/`:

- `settings.sqlx`: one line for each value, such as `10 AS overlap_seconds`, with a note on what it does.
- `prompts.sqlx`: what we ask Gemini. A follow-up only needs its extra lines; the standard prompt is put after them.
- `retries.sqlx`: which prompt to use after each kind of failure, in order. For example
  `'refused', ['consent', 'only_writing_down']` uses `consent` after the first refusal, then `only_writing_down`, and then
  rejects the part. `'same'` repeats the prompt that was just used.

To add a follow-up, add it to `prompts.sqlx`, and put its name in a list in `retries.sqlx`. `max_attempts` stays the limit
for each part.

Change a value, then run `just deploy`. It stops if a name is wrong. In BigQuery the three are views, so
`SELECT * FROM audio_transcription_bq.settings` (or `just settings`) shows what is in use. A view edited in the console
works at once, but the next deploy replaces it.

Changing the split length, the overlap or the model makes new parts, so recordings that are already finished **would be sent
and paid for again**. Changing a prompt, a retry or a check only affects parts that aren't finished.

### Speech missing at the end

Gemini sometimes stops early and still reports success. If more than `max_missing_at_end` seconds of speech come after the last
turn, the answer is `stopped_early` and is tried again. Complete answers had at most 10 such seconds; answers with the last third
cut off had at least 27. A gap in the middle isn't caught during
a run, only by `just validate`. On 26 complete answers that check gave no false
alarms. It found 60 of 78 one-minute cuts that we made, and 75 of 78 two-minute cuts.

### Missing parts

If a part is rejected, the call is still saved. Its summary starts with `INCOMPLETE:` and the missing times, `complete` is false,
and the transcript has a `[MISSING ...]` line in the gap. If an answer was only `too_short` or `stopped_early`, the longest one is
kept under a `[CHECK ...]` line instead. `missing_parts` has one row for each piece, with `found_at` and
`fixed_at`. After `just retry` and `just run`, only that part is sent, and the full transcript replaces the incomplete one.

### Repeated text

A stuck answer repeats itself, but so does a hold message. The first repeated answer is always tried again. If the second
one repeats the same phrases (`min_same_repeats`), at a speed people can speak (`max_words_per_minute`), the part is accepted
and shown as `really_repeats`.

## Cost of each run

`run_costs` has one row for each run, also if it failed or was cancelled:

| Column | What it is |
|---|---|
| `audio_usd`, `prompt_usd` | Input: the audio, and our instructions. Together `input_usd` |
| `answer_usd`, `thinking_usd` | Output: the text we get, and thinking. Together `output_usd` |
| `failed_usd` | How much of `gemini_usd` went to answers that failed a check |
| `python_usd`, `query_usd` | Measuring new recordings, and BigQuery's queries |
| `total_usd`, `usd_per_audio_minute` | Everything together |

It also has the token counts and the prices used, so a price change doesn't alter old rows. Costs are worked out from tokens
and list prices, not read from a bill. `query_usd` ignores BigQuery's free 1 TiB a month and leaves out the last few queries
of the run. A cancelled run is closed by the next one, and only if the same account runs it are its queries counted.

## Validation

Nothing is validated unless you ask. Every request is kept in `validations`, with who asked and when.

- `just validate` looks at the whole saved transcript: missing parts, speed, repeated text, speech without text for more than
  15 seconds, times out of order, hidden details, no summary. The verdict is `passed`, `needs_review`, or
  `partly_checked` if a check wasn't possible: transcripts from before 29 December have no times, so gaps can't be seen. No check
  can tell whether the words are right.
- `just validate-ui`, `just approve` and `just reject` are for someone who listened to the call. The page is the easy way: see
  [validate-ui](../validate-ui/README.md). `reject` puts the transcript into `rejected`; a later
  `approve` marks it as fixed. The transcript stays in `results`, and it isn't sent to Gemini again.

## Rejected

`rejected` keeps every rejection, with `fixed_at` once it is solved. `what` is `part` (no usable answer after all tries), `file` (not
readable) or `transcript` (rejected by a person). It is updated at the end of each run and by
`just approve` and `just reject`. `missing_parts` is
narrower: the gaps in saved transcripts, with their times.

## Why it can't pay twice

- Every request is written to `attempts` **before** it is sent, so 4 tries is a hard limit even after a crash.
- `run_lock` lets one run work at a time. A second run stops at once. A cancelled run keeps the lock for up to 2 hours.
- Finished parts are never sent again.
- If Gemini ignores the section and reads the whole file, the part is rejected as `section_ignored`, not repeated.

## Schedule

The BigQuery scheduled query `Audio transcription B - hourly` runs `CALL audio_transcription_bq.run_pipeline('')` as a service
account. **It is set to on-demand for now**: to go live, change Repeats to every hour.

- A run that finds nothing bills about 335 MB of queries. Every hour uses about a quarter of the free allowance, every 30 minutes
  about half, and every 5 minutes about three times all of it.
- The scheduled query says `SUCCEEDED` even if a recording was rejected. Check `just rejected`.
- The service account needs all of these. Without the two marked *, new recordings are rejected as `not_readable`:

| Role | On |
|---|---|
| BigQuery Data Editor | datasets `audio_transcription_bq` and `audio_transcription` |
| BigQuery Job User | the project |
| BigQuery User * | the project (it lists its own jobs) |
| BigQuery Connection User | connection `audio_connection` |
| BigQuery ObjectRef Reader * | connection `audio_connection` (it opens the recordings) |

After adding a missing role, use `just retry <file>` so that those recordings are tried again.
