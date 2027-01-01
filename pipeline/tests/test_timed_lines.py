"""How a Gemini answer with times is read, and how we notice that it stopped early. Runs the real SQL offline."""

import json

import pytest

from tests.offline_sql import TOOL, ask_tool, compiled_sql

pytestmark = pytest.mark.skipif(not TOOL.exists(), reason="run just setup first")


def turn(time: str, speaker: str, text: str) -> dict[str, str]:
    return {"time": time, "speaker": speaker, "text": text}


def sql_text(answer: object) -> str:
    return json.dumps(json.dumps(answer))


def test_an_answer_is_written_as_lines() -> None:
    lines = [
        turn("00:05", "Speaker 1", "Hello\nthere."),
        turn("6:55", "Speaker 2:", " Hi. "),
        turn("1:02:15", "Music", "[music]"),
        turn("soon", "Speaker 1", "Bye."),
        turn("62:20", "Speaker 1", " "),
    ]
    select = f"""SELECT TO_JSON_STRING([write_lines(lines, TRUE), write_lines(lines, FALSE)]) AS answer
        FROM (SELECT answer_lines({sql_text({"lines": lines})}) AS lines)"""
    assert ask_tool(compiled_sql(), select) == [
        [
            "[00:00:05] Speaker 1: Hello there.\n[00:06:55] Speaker 2: Hi.\n[01:02:15] [music]\nSpeaker 1: Bye.",
            "Speaker 1: Hello there.\nSpeaker 2: Hi.\n[music]\nSpeaker 1: Bye.",
        ]
    ]


@pytest.mark.parametrize("answer", ['"I can\'t help with that"', '""', json.dumps('{"transcript": "Speaker 1: hi"}')])
def test_an_answer_without_lines_has_none(answer: str) -> None:
    select = f"SELECT TO_JSON_STRING([CAST(answer_lines({answer}) IS NULL AS STRING)]) AS answer"
    assert ask_tool(compiled_sql(), select) == [["true"]]


def test_speech_after_the_last_line_is_counted() -> None:
    """A part from 100 to 300 seconds. People talk all the time, except in the last 50 seconds."""
    speech = [1.0] * 10 + [0.0] * 2 + [1.0] * 5
    stopped = {"lines": [turn("02:00", "Speaker 1", "ten words " * 5), turn("01:50", "Speaker 2", "yes")]}
    complete = {"lines": [turn("04:05", "Speaker 1", "Goodbye.")]}
    select = " UNION ALL ".join(
        f"""SELECT TO_JSON_STRING([CAST(missing_at_end(answer_lines({sql_text(answer)}), {speech}, 300.0) AS STRING)])
            AS answer"""
        for answer in (stopped, complete)
    )
    # The last word was at 2:00 + 5 seconds for 10 words + 5 to be safe = 130. Speech ends at 250.
    assert sorted(ask_tool(compiled_sql(), select)) == [["0"], ["120"]]


def test_speech_without_text_is_found_only_inside_the_part() -> None:
    """People talk all the time. The part is from 100 to 300 seconds, and 10 words are given 10 seconds."""
    every_10 = [f"({second}, 10)" for second in range(100, 300, 10)]
    skipped = every_10[:8] + every_10[12:]  # nothing from 180 to 220
    select = " UNION ALL ".join(
        f"""SELECT TO_JSON_STRING([CAST(longest_gap(
            ARRAY<STRUCT<second INT64, words INT64>>[{", ".join(lines)}], {[1.0] * 12}, {start}, 300.0) AS STRING)])
            AS answer"""
        for lines, start in ((every_10, 100.0), (skipped, 100.0), (every_10, 0.0))
    )
    # Started at 0, the silent first 75 seconds would count as well.
    assert sorted(ask_tool(compiled_sql(), select)) == [["0"], ["40"], ["75"]]
