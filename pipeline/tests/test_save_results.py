"""The contact and date of each call come from the manifest. Runs the real SQL offline on made-up rows."""

import re

import pytest

from tests.offline_sql import TOOL, ask_tool, compiled_sql

pytestmark = pytest.mark.skipif(not TOOL.exists(), reason="run just setup first")

BUCKET = "gs://df-poc-app-dev-audio-mp4-raw"


def test_manifest_names_match_with_and_without_mp4() -> None:
    sql = compiled_sql()
    found = re.search(r"USING \((.*?)\n  \) s\n  ON t\.file_name", sql["save_results"], re.S)
    assert found
    calls = found[1].replace("settings.", "(SELECT AS STRUCT * FROM settings).")
    # Joining parts is JavaScript, which has its own tests.
    calls = re.sub(
        r"`[\w.-]+\.join_parts`\((ARRAY_AGG\(.*?\)), .*?\) AS joined", r"ARRAY_TO_STRING(\1, '') AS joined", calls
    )
    names = ["plain.mp4", "LOUD.MP4", "full.mp4", "unknown.mp4"]
    tables = {
        "settings": sql["settings"],
        "incoming_files": f"SELECT CONCAT('{BUCKET}/', name) AS uri, name AS md5_hash, 1 AS generation"
        + f" FROM UNNEST({names}) AS name",
        "finished_parts": "SELECT name AS recording_key, 1 AS part, 1 AS parts, FALSE AS missing,"
        + " FALSE AS text_kept, 0.0 AS missing_from,"
        + " 9.0 AS missing_to, 'success' AS outcome, 'words' AS transcript, 'about' AS summary, 'en' AS language"
        + f" FROM UNNEST({names}) AS name",
        "call_manifest": "SELECT 'plain' AS file_name, 'id 1' AS contact_id, DATE '2026-01-18' AS call_date"
        + " UNION ALL SELECT 'LOUD', 'id 2', NULL UNION ALL SELECT 'full.mp4', 'id 3', DATE '2026-01-19'",
    }
    parts = ", ".join(f"{name} AS ({query}\n)" for name, query in tables.items())
    columns = "file_name, contact_id, CAST(call_date AS STRING)"
    rows = ask_tool(sql, f"WITH {parts} SELECT TO_JSON_STRING([{columns}]) AS answer FROM ({calls})")
    assert sorted(rows, key=str) == [
        ["LOUD.MP4", "id 2", None],
        ["full.mp4", "id 3", "2026-01-19"],
        ["plain.mp4", "id 1", "2026-01-18"],
        ["unknown.mp4", None, None],
    ]
