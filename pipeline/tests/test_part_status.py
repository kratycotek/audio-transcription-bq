"""What happens after each kind of failure, with made-up answers. Runs the real SQL offline with Google's own tool."""

import json
from typing import NamedTuple

import pytest

from tests.offline_sql import TOOL, compiled_sql, run_offline

pytestmark = pytest.mark.skipif(not TOOL.exists(), reason="run just setup first")

HOLD = "Speaker 1: thank you for holding, one of our agents will be with you shortly, please stay on the line. "
ADVERT = "Speaker 1: did you know you can also pay your bill online at any time of the day or night. "
LOOP = "and then he said that we should go over there again "


class Answer(NamedTuple):
    outcome: str
    prompt: str = "standard"
    transcript: str = "Speaker 1: hello"
    forgiven: bool = False


class Status(NamedTuple):
    state: str | None
    prompt: str | None
    outcome: str | None


REFUSED, HOLDING = Answer("refused"), Answer("repeated_text", transcript=(HOLD + ADVERT) * 6)
HOLDING_AGAIN = Answer("repeated_text", "got_stuck", (HOLD + ADVERT) * 5 + "Speaker 2: hello, how can I help")

# What Gemini answered so far, the oldest first, and what must happen next.
CASES: dict[str, tuple[list[Answer], Status]] = {
    "a new part": ([], Status("waiting", "standard", None)),
    "refused once": ([REFUSED], Status("waiting", "consent", "refused")),
    "refused twice": ([REFUSED] * 2, Status("waiting", "only_writing_down", "refused")),
    "refused 4 times": ([REFUSED] * 4, Status("rejected", None, "refused")),
    "details hidden": ([Answer("redacted")], Status("waiting", "keep_details", "redacted")),
    "cut off": ([Answer("truncated")], Status("waiting", "got_stuck", "truncated")),
    "stopped early": ([Answer("stopped_early")], Status("waiting", "left_out_speech", "stopped_early")),
    "speech skipped": ([Answer("skipped_speech")], Status("waiting", "left_out_speech", "skipped_speech")),
    "speech skipped 3 times": ([Answer("skipped_speech")] * 3, Status("rejected", None, "skipped_speech")),
    "speech skipped, then not": (
        [Answer("skipped_speech"), Answer("success", "left_out_speech")],
        Status("done", None, "success"),
    ),
    "another failure starts its own list": (
        [REFUSED, Answer("too_short", "consent")],
        Status("waiting", "left_out_speech", "too_short"),
    ),
    "a technical error keeps the prompt": (
        [REFUSED, Answer("api_error", "consent")],
        Status("waiting", "consent", "api_error"),
    ),
    "a stopped run keeps the prompt": (
        [REFUSED, Answer("started", "consent")],
        Status("waiting", "consent", "started"),
    ),
    "the list ends before the last try": ([Answer("safety_block")] * 3, Status("rejected", None, "safety_block")),
    "not in the list": ([Answer("section_ignored")], Status("rejected", None, "section_ignored")),
    "success": ([REFUSED, Answer("success", "consent")], Status("done", None, "success")),
    "retry starts again": ([Answer("refused", forgiven=True)] * 4, Status("waiting", "standard", None)),
    "a hold message, first time": ([HOLDING], Status("waiting", "got_stuck", "repeated_text")),
    "a hold message, second time": ([HOLDING, HOLDING_AGAIN], Status("done", "got_stuck", "really_repeats")),
    "a hold message after an error": (
        [HOLDING, Answer("api_error"), HOLDING_AGAIN],
        Status("done", "got_stuck", "really_repeats"),
    ),
    "stuck on other phrases": (
        [HOLDING, Answer("repeated_text", transcript=LOOP * 20)],
        Status("waiting", "got_stuck", "repeated_text"),
    ),
    "stuck, faster than people speak": (
        [Answer("repeated_text", transcript=LOOP * 300)] * 2,
        Status("waiting", "got_stuck", "repeated_text"),
    ),
}


@pytest.fixture(scope="module")
def found() -> dict[str, Status]:
    """All cases in one query, because the tool takes seconds to start. Each case is a 5-minute recording."""
    sql = compiled_sql()
    recordings = ", ".join(json.dumps(case) for case in CASES)
    attempts = ", ".join(
        f"STRUCT({json.dumps(f'{case}|0.000-300.000|gemini_3_5_flash_lite')} AS part_key, {number} AS attempt,"
        + f" '{answer.outcome}' AS outcome, '' AS detail, '{answer.prompt}' AS prompt_name,"
        + f" {json.dumps(answer.transcript)} AS transcript, '' AS summary, 'en' AS language,"
        + f" {answer.forgiven} AS forgiven)"
        for case, (answers, _) in CASES.items()
        for number, answer in enumerate(answers, 1)
    )
    tables = {
        "recordings": "SELECT name AS recording_key, name AS file_name, 'gs://a.mp4' AS uri, 300.0 AS seconds,"
        + f" [0.5] AS speech FROM UNNEST([{recordings}]) AS name",
        "attempts": f"SELECT * FROM UNNEST([{attempts}])",
    }
    answers = run_offline(sql, tables, "file_name, state, prompt_name, outcome", "part_status")
    return {str(case): Status(*rest) for case, *rest in answers}


@pytest.mark.parametrize("case", CASES)
def test_what_happens_next(found: dict[str, Status], case: str) -> None:
    expected = CASES[case][1]
    assert (found[case].state, found[case].outcome) == (expected.state, expected.outcome)
    if expected.state == "waiting":
        assert found[case].prompt == expected.prompt
