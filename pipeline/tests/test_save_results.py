"""What is saved for each call besides its text. Runs the real SQL offline on made-up rows."""

import re

import pytest

from tests.offline_sql import TOOL, ask_tool, compiled_sql

pytestmark = pytest.mark.skipif(not TOOL.exists(), reason="run just setup first")

BUCKET = "gs://df-poc-app-dev-audio-mp4-raw"


def saved_calls(names: list[str], columns: str, **more: str) -> list[list[str | None]]:
    """These columns of what save_results would save for these finished calls."""
    sql = compiled_sql()
    found = re.search(r"USING \((.*?)\n  \) s\n  ON t\.file_name", sql["save_results"], re.S)
    assert found
    calls = found[1].replace("settings.", "(SELECT AS STRUCT * FROM settings).")
    # Joining parts is JavaScript, which has its own tests.
    calls = re.sub(
        r"`[\w.-]+\.join_parts`\((ARRAY_AGG\(.*?\)), .*?\) AS joined", r"ARRAY_TO_STRING(\1, '') AS joined", calls
    )
    tables = {
        "settings": sql["settings"],
        "incoming_files": f"SELECT CONCAT('{BUCKET}/', name) AS uri, name AS md5_hash, 1 AS generation"
        + f" FROM UNNEST({names}) AS name",
        "finished_parts": "SELECT name AS recording_key, name AS part_key, 1 AS part, 1 AS parts, FALSE AS missing,"
        + " FALSE AS text_kept, 0.0 AS missing_from,"
        + " 9.0 AS missing_to, 'success' AS outcome, 'words' AS transcript, 'about' AS summary, 'en' AS language"
        + f" FROM UNNEST({names}) AS name",
        "call_manifest": "SELECT '' AS file_name, '' AS contact_id, CURRENT_DATE() AS call_date",
        "attempts": "SELECT '' AS recording_key, '' AS part_key, FALSE AS forgiven,"
        + " CURRENT_TIMESTAMP() AS started_at, CURRENT_TIMESTAMP() AS finished_at",
    } | more
    parts = ", ".join(f"{name} AS ({query}\n)" for name, query in tables.items())
    return ask_tool(sql, f"WITH {parts} SELECT TO_JSON_STRING([{columns}]) AS answer FROM ({calls})")


def test_manifest_names_match_with_and_without_mp4() -> None:
    rows = saved_calls(
        ["plain.mp4", "LOUD.MP4", "full.mp4", "unknown.mp4"],
        "file_name, contact_id, CAST(call_date AS STRING)",
        call_manifest="SELECT 'plain' AS file_name, 'id 1' AS contact_id, DATE '2026-01-18' AS call_date"
        + " UNION ALL SELECT 'LOUD', 'id 2', NULL UNION ALL SELECT 'full.mp4', 'id 3', DATE '2026-01-19'",
    )
    assert sorted(rows, key=str) == [
        ["LOUD.MP4", "id 2", None],
        ["full.mp4", "id 3", "2026-01-19"],
        ["plain.mp4", "id 1", "2026-01-18"],
        ["unknown.mp4", None, None],
    ]


def test_processing_time_counts_shared_waits_once() -> None:
    def tried(name: str, part: str, start: int, end: int, forgiven: str = "NULL") -> str:
        times = f"TIMESTAMP_SECONDS({start}) AS started_at, TIMESTAMP_SECONDS({end}) AS finished_at"
        return f"SELECT '{name}' AS recording_key, '{part}' AS part_key, {forgiven} AS forgiven, {times}"

    tries = [
        tried("two.mp4", "two.mp4", 0, 100),  # both parts were sent in one query
        tried("two.mp4", "two.mp4, part 2", 0, 100),
        tried("two.mp4", "two.mp4", 200, 211),  # asked again
        tried("two.mp4", "two.mp4", 300, 350, "TRUE"),  # from before a retry
        tried("two.mp4", "another split", 400, 450),
    ]
    finished = " UNION ALL ".join(
        f"SELECT '{name}' AS recording_key, '{key}' AS part_key, {part} AS part, {parts} AS parts, FALSE AS missing,"
        + " FALSE AS text_kept, 0.0 AS missing_from, 9.0 AS missing_to, 'success' AS outcome, 'words' AS transcript,"
        + " 'about' AS summary, 'en' AS language"
        for name, key, part, parts in [
            ("two.mp4", "two.mp4", 1, 2),
            ("two.mp4", "two.mp4, part 2", 2, 2),
            ("old.mp4", "old.mp4", 1, 1),
        ]
    )
    rows = saved_calls(
        ["two.mp4", "old.mp4"],
        "file_name, CAST(processing_time AS STRING)",
        attempts=" UNION ALL ".join(tries),
        finished_parts=finished,
    )
    assert sorted(rows, key=str) == [["old.mp4", None], ["two.mp4", "111"]]


def test_a_language_is_always_written_the_same_way() -> None:
    written = ["en", "en-US", "english", " English ", "pl", "zh_Hans", "xx", "English, Spanish", "", None]
    listed = ", ".join("NULL" if name is None else f"'{name}'" for name in written)
    names = f"SELECT language_name(name) FROM UNNEST([{listed}]) AS name WITH OFFSET i ORDER BY i"
    select = f"SELECT TO_JSON_STRING(ARRAY({names})) AS answer"
    assert ask_tool(compiled_sql(), select) == [
        ["English", "English", "English", "English", "Polish", "Chinese", "xx", "English, Spanish", None, None]
    ]
