# Commands for the pipeline. Run `just` to list them.

set shell := ["bash", "-euo", "pipefail", "-c"]

export PATH := justfile_directory() / "pipeline/tools/node_modules/.bin" + ":" + env("PATH")
dataset := "audio_transcription_bq"
query := "bq --project_id=df-poc-app-dev --location=US -q query --use_legacy_sql=false --max_rows=100"

_default:
    @just --list --unsorted

# Install the tools into this folder
setup:
    cd pipeline/tools && npm ci --no-audit --no-fund && bash get_sql_tool.sh
    cd pipeline && uv sync
    cd validate-ui && uv sync
    echo '{"projectId": "df-poc-app-dev", "location": "US"}' > pipeline/dataform/.df-credentials.json

# Show every setting that is deployed
settings:
    {{ query }} --format=prettyjson 'SELECT * FROM {{ dataset }}.settings'
    {{ query }} 'SELECT * FROM {{ dataset }}.retries'
    {{ query }} --format=prettyjson 'SELECT * FROM {{ dataset }}.prompts'

# Create or update everything in BigQuery. Another source: just deploy gs://bucket/folder
deploy source="":
    cd pipeline/dataform && dataform run --tags deploy {{ if source == "" { "" } else { "--vars source=" + source } }}

# Transcribe new files whose name matches, for example: just run test.mp4. This costs money
run pattern:
    {{ query }} 'CALL {{ dataset }}.run_pipeline("{{ pattern }}")' > /dev/null
    just status "{{ pattern }}"

# Show every part: done, waiting or rejected
status pattern="":
    {{ query }} 'SELECT file_name, part, parts, ROUND(start_second) AS start, ROUND(end_second) AS finish, state, outcome, attempts FROM {{ dataset }}.part_status WHERE REGEXP_CONTAINS(file_name, "{{ pattern }}") ORDER BY 1, 2'

# Show what is rejected and why
rejected:
    {{ query }} 'SELECT * EXCEPT(reject_key, recording_key, fixed_at) FROM {{ dataset }}.rejected WHERE fixed_at IS NULL ORDER BY file_name, part'

# Let our SQL checks look at saved transcripts: just validate test.mp4, or just validate <run_id>
validate target:
    said=$({{ query }} --format=none --parameter={{ quote("target::" + target) }} 'CALL {{ dataset }}.validate(@target)') || { echo "$said"; exit 1; }
    {{ query }} 'SELECT file_name, verdict, problems, not_checked FROM {{ dataset }}.validations WHERE method = "checks" QUALIFY validated_at = MAX(validated_at) OVER () ORDER BY file_name'

# Listen to calls in the browser, and approve or reject their transcripts
validate-ui:
    cd validate-ui && uv run python -m app

# After listening: this transcript is good
approve file note="": (_decide file "approved" note)

# After listening: this transcript is not usable, for example: just reject test.mp4 "wrong names"
reject file reason: (_decide file "rejected" reason)

_decide file verdict note:
    said=$({{ query }} --format=none --parameter={{ quote("file::" + file) }} --parameter={{ quote("verdict::" + verdict) }} --parameter={{ quote("note::" + note) }} 'CALL {{ dataset }}.save_decision(@file, @verdict, @note)') || { echo "$said"; exit 1; }
    echo {{ quote(file + ": " + verdict) }}

# Show the validations so far, the newest first
validations:
    {{ query }} 'SELECT file_name, method, verdict, problems, not_checked, note, validated_by, validated_at FROM {{ dataset }}.validations ORDER BY validated_at DESC, file_name'

# Show the pieces that are missing from saved transcripts
missing:
    {{ query }} 'SELECT * EXCEPT(part_key, recording_key) FROM {{ dataset }}.missing_parts WHERE fixed_at IS NULL ORDER BY file_name, part'

# Show every failed try: what stopped it, the prompt used and what happened next
failed-tries:
    {{ query }} 'SELECT * EXCEPT(started_at) FROM {{ dataset }}.failed_tries ORDER BY file_name, attempt'

# Let rejected parts be tried again. Finished parts are kept
retry pattern:
    {{ query }} 'CALL {{ dataset }}.retry_rejected("{{ pattern }}")'

# Ask again for finished parts where speech was skipped. Free until the next run
retry-gaps pattern:
    {{ query }} 'CALL {{ dataset }}.retry_gaps("{{ pattern }}")'

# Show what each recording cost
costs:
    {{ query }} 'SELECT file_name, minutes, requests, audio_tokens, prompt_tokens, answer_tokens, thinking_tokens, ROUND(input_usd, 5) AS input, ROUND(answer_usd, 5) AS answer, ROUND(thinking_usd, 5) AS thinking, ROUND(failed_usd, 5) AS of_which_failed, ROUND(gemini_usd, 5) AS gemini, ROUND(python_usd, 5) AS python, ROUND(total_usd, 5) AS total FROM {{ dataset }}.costs ORDER BY file_name'

# Show what each run cost, split into audio, prompt, answer, thinking, Python and queries
run-costs:
    {{ query }} 'SELECT run_id, state, started_at, recordings AS files, requests, failed_requests AS failed, ROUND(audio_minutes, 1) AS minutes, input_tokens, answer_tokens, thinking_tokens, ROUND(audio_usd, 5) AS audio, ROUND(prompt_usd, 5) AS prompt, ROUND(answer_usd, 5) AS answer, ROUND(thinking_usd, 5) AS thinking, ROUND(failed_usd, 5) AS of_which_failed, ROUND(python_usd, 5) AS python, ROUND(query_usd, 5) AS queries, ROUND(total_usd, 5) AS total FROM {{ dataset }}.run_costs ORDER BY started_at DESC'

# Show what every request of one run cost
request-costs run_id:
    {{ query }} 'SELECT file_name, ROUND(start_second) AS start, attempt, outcome, audio_tokens, prompt_tokens, answer_tokens, thinking_tokens, ROUND(audio_usd, 5) AS audio, ROUND(prompt_usd, 5) AS prompt, ROUND(answer_usd, 5) AS answer, ROUND(thinking_usd, 5) AS thinking, ROUND(total_usd, 5) AS total FROM {{ dataset }}.request_costs WHERE run_id = "{{ run_id }}" ORDER BY 1, 2, 3'

# Run all checks. Free
check: (_check-python "pipeline") (_check-python "validate-ui")
    cd pipeline/dataform && dataform compile > /dev/null
    node --test pipeline/tests/*.test.js

_check-python folder:
    cd {{ folder }} && uv run ruff check . && uv run ruff format --check . && uv run basedpyright --warnings && uv run pytest -q
