"""The cost split, the transcript checks and the list of rejects. Runs the real SQL offline on made-up rows."""

import json

import pytest

from tests.offline_sql import TOOL, compiled_sql, run_offline

pytestmark = pytest.mark.skipif(not TOOL.exists(), reason="run just setup first")

MODEL = "gemini_3_5_flash_lite"
SAVED = "TIMESTAMP '2026-12-29 10:00:00'"


def recordings(*names: str, seconds: str = "300.0", tries: int = 1) -> str:
    return (
        f"SELECT name AS recording_key, name AS file_name, 'gs://a.mp4' AS uri, {seconds} AS seconds,"
        + f" 'broken' AS error, {tries} AS measure_tries,"
        + " ARRAY(SELECT 1.0 FROM UNNEST(GENERATE_ARRAY(1, 12))) AS speech"
        + f" FROM UNNEST({list(names)}) AS name"
    )


def attempt(call: str, outcome: str, response: object = None) -> str:
    return (
        f"SELECT '{call}|0.000-300.000|{MODEL}' AS part_key, '{call}' AS recording_key, 1 AS attempt,"
        + f" '{outcome}' AS outcome, 'why' AS detail, 'standard' AS prompt_name,"
        + " 'words' AS transcript, 'about' AS summary, 'en' AS language,"
        + f" FALSE AS forgiven, 0.001 AS gemini_usd, 'run 1' AS run_id, {SAVED} AS started_at, 11000 AS input_tokens,"
        + f" 3000 AS output_tokens, PARSE_JSON('{json.dumps(response)}') AS full_response"
    )


def test_a_request_is_split_and_uses_the_prices_of_its_run() -> None:
    usage = {
        "prompt_tokens_details": [
            {"modality": "TEXT", "token_count": 1000},
            {"modality": "AUDIO", "token_count": 10000},
        ],
        "thoughts_token_count": 500,
    }
    tables = {
        "recordings": recordings("a.mp4"),
        "attempts": attempt("a.mp4", "success", {"usage_metadata": usage}),
        "run_costs": "SELECT 'run 1' AS run_id, 1.0 AS input_price, 2.0 AS output_price",
        "results": "SELECT 'a.mp4' AS file_name, 'a.mp4' AS recording_key",
    }
    tokens = "audio_tokens, prompt_tokens, answer_tokens, thinking_tokens"
    dollars = "audio_usd, prompt_usd, answer_usd, thinking_usd, total_usd"
    columns = ", ".join(f"CAST(ROUND({name}, 6) AS STRING)" for name in f"{tokens}, {dollars}".split(", "))
    assert run_offline(compiled_sql(), tables, columns, "request_costs") == [
        ["10000", "1000", "2500", "500", "0.01", "0.001", "0.005", "0.001", "0.017"]
    ]


def test_the_cost_of_a_recording_that_is_no_longer_listed_is_kept() -> None:
    tables = {
        "recordings": recordings("a.mp4") + " UNION ALL " + recordings("new.mp4"),
        "attempts": " UNION ALL ".join(attempt(name, "success") for name in ("a.mp4", "removed", "unknown")),
        "results": "SELECT 'podcast.mp4' AS file_name, 'removed' AS recording_key",
    }
    tables["recordings"] = f"SELECT *, 0 AS measure_slot_ms FROM ({tables['recordings']})"
    tables["run_costs"] = "SELECT 'run 1' AS run_id, 1.0 AS input_price, 2.0 AS output_price"
    sql = compiled_sql()
    tables |= {name: sql[name] for name in ("settings", "request_costs")}  # a view that costs reads
    columns = (
        "file_name, CAST(input_tokens AS STRING), CAST(output_tokens AS STRING), CAST(ROUND(total_usd, 6) AS STRING)"
    )
    assert sorted(run_offline(sql, tables, columns, "costs"), key=str) == [
        ["a.mp4", "11000", "3000", "0.017"],
        ["new.mp4", None, None, "0"],
        ["no longer listed", "11000", "3000", "0.017"],
        ["podcast.mp4", "11000", "3000", "0.017"],
    ]


def timed(starts: list[int]) -> str:
    """A turn of 50 different words at each of these seconds."""
    return "\\n".join(
        f"[00:{at // 60:02}:{at % 60:02}] Speaker 1: " + " ".join(f"w{at}x{i}" for i in range(50)) for at in starts
    )


def test_checks_find_what_is_wrong_with_a_transcript() -> None:
    every_20 = list(range(0, 300, 20))
    texts = {
        "good.mp4": timed(every_20),
        "gap.mp4": timed([at for at in every_20 if not 100 <= at < 160]),
        "order.mp4": timed([0, 60, 20, 40, *every_20[4:]]),
        "late.mp4": timed([*every_20, 320]),
        "repeats.mp4": "\\n".join(
            f"[00:{at // 60:02}:{at % 60:02}] Speaker 1: " + "oh my god " * 13 for at in every_20
        ),
    }
    row = "'{0}' AS file_name, '{0}' AS recording_key, {1} AS finished_at, TRUE AS complete, 'about' AS summary"
    results = [
        f"SELECT {row.format(name, SAVED)}, REGEXP_REPLACE('{text}', r'(?m)^\\[[\\d:]+\\] ', '') AS transcript,"
        + f" '{text}' AS timed_transcript"
        for name, text in texts.items()
    ]
    plain = " ".join(f"w{i}" for i in range(600))
    results.append(f"SELECT {row.format('old.mp4', SAVED)}, '{plain}', CAST(NULL AS STRING)")
    tables = {
        "recordings": recordings(*texts, "old.mp4"),
        "attempts": attempt("good.mp4", "success"),
        "results": " UNION ALL ".join(results),
    }
    found = run_offline(compiled_sql(), tables, "file_name, problems, not_checked", "transcript_checks")
    assert sorted(found, key=str) == [
        ["gap.mp4", "50 seconds of speech without text", None],
        ["good.mp4", "", None],
        ["late.mp4", "a line starts after the recording ends", None],
        ["old.mp4", "", "gaps and times: this transcript has no times"],
        ["order.mp4", "times jump back 40 seconds", None],
        ["repeats.mp4", "99% repeated", None],
    ]


def test_rejects_are_parts_files_and_transcripts_a_person_rejected() -> None:
    def decision(name: str, verdict: str, hour: int, saved: str = SAVED) -> str:
        return (
            f"SELECT '{name}' AS file_name, '{name}' AS recording_key, 'run 1' AS run_id,"
            + f" {saved} AS transcript_saved_at, 'person' AS method, '{verdict}' AS verdict, 'wrong names' AS note,"
            + f" TIMESTAMP '2026-12-29 {hour}:00:00' AS validated_at"
        )

    names = ["rejected.mp4", "changed mind.mp4", "replaced.mp4"]
    tables = {
        "recordings": recordings("a.mp4", "b.mp4")
        + " UNION ALL "
        + recordings("broken.mp4", seconds="CAST(NULL AS FLOAT64)", tries=4),
        "attempts": attempt("a.mp4", "section_ignored") + " UNION ALL " + attempt("b.mp4", "success"),
        "results": f"SELECT name AS file_name, {SAVED} AS finished_at FROM UNNEST({names}) AS name",
        "validations": " UNION ALL ".join(
            [
                decision("rejected.mp4", "rejected", 11),
                decision("changed mind.mp4", "rejected", 11),
                decision("changed mind.mp4", "approved", 12),
                decision("replaced.mp4", "rejected", 11, "TIMESTAMP '2026-12-28 10:00:00'"),
            ]
        ),
    }
    found = run_offline(compiled_sql(), tables, "what, file_name, outcome, detail, run_id", "current_rejects")
    assert sorted(found, key=str) == [
        ["file", "broken.mp4", "not_readable", "broken", None],
        ["part", "a.mp4", "section_ignored", "why", "run 1"],
        ["transcript", "rejected.mp4", "rejected_by_person", "wrong names", "run 1"],
    ]
