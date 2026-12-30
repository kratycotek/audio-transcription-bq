"""Which calls can be saved, and what is said about the parts that failed. Runs the real SQL offline."""

import pytest

from tests.offline_sql import TOOL, compiled_sql, run_offline

pytestmark = pytest.mark.skipif(not TOOL.exists(), reason="run just setup first")

# Each call is 30 minutes, so 3 parts. `section_ignored` is rejected at once; no answer yet means waiting.
CALLS = {
    "whole": ["success", "success", "success"],
    "middle": ["success", "section_ignored", "success"],
    "last two": ["success", "section_ignored", "section_ignored"],
    "nothing": ["section_ignored"] * 3,
    "doubtful": ["success", "too_short", "success"],
    "still busy": ["success", "section_ignored", None],
}
SECTIONS = ["0.000-600.000", "590.000-1200.000", "1190.000-1800.000"]


REJECTED = "section_ignored"


def test_finished_calls_and_their_gaps() -> None:
    attempts = ", ".join(
        f"STRUCT('{call}|{section}|gemini_3_5_flash_lite' AS part_key, {number} AS attempt, '{tried}' AS outcome,"
        + " '' AS detail, 'standard' AS prompt_name, 'words' AS transcript, 'about' AS summary, 'en' AS language,"
        + " FALSE AS forgiven)"
        for call, outcomes in CALLS.items()
        for section, outcome in zip(SECTIONS, outcomes, strict=True)
        if outcome
        # A doubtful answer is only used once the part is rejected.
        for number, tried in enumerate([outcome, REJECTED] if outcome == "too_short" else [outcome], 1)
    )
    tables = {
        "recordings": "SELECT name AS recording_key, name AS file_name, 'gs://a.mp4' AS uri, 1800.0 AS seconds,"
        + f" [0.5] AS speech FROM UNNEST({list(CALLS)}) AS name",
        "attempts": f"SELECT * FROM UNNEST([{attempts}])",
    }
    rows = run_offline(compiled_sql(), tables, "file_name, CAST(part AS STRING), transcript, summary", "finished_parts")
    found: dict[str | None, list[list[str | None]]] = {}
    for call, *rest in sorted(rows, key=str):
        found.setdefault(call, []).append(rest[1:])

    def gap(start: str, end: str) -> list[str | None]:
        return [f"[MISSING {start} to {end}: this part could not be transcribed]", None]

    words: list[str | None] = ["words", "about"]
    assert found == {
        "whole": [words] * 3,
        "middle": [words, gap("00:10:00", "00:19:50"), words],
        "doubtful": [
            words,
            ["[CHECK 00:10:00 to 00:19:50: some speech may be missing from this part]\nwords", "about"],
            words,
        ],
        "last two": [words, gap("00:10:00", "00:20:00"), gap("00:20:00", "00:30:00")],
        "nothing": [gap("00:00:00", "00:10:00"), gap("00:10:00", "00:20:00"), gap("00:20:00", "00:30:00")],
    }
