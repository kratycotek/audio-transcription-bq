"""What the failed_tries view says about made-up blocks. No real call has been blocked yet."""

import json

import pytest

from tests.offline_sql import TOOL, compiled_sql, run_offline

BLOCKED = {"category": "HARM_CATEGORY_HARASSMENT", "probability": "HIGH", "blocked": True}
ALLOWED = {"category": "HARM_CATEGORY_HATE_SPEECH", "probability": "NEGLIGIBLE"}
TRIES: list[tuple[str, dict[str, object]]] = [
    ("safety_block", {"candidates": [{"finish_reason": "SAFETY", "safety_ratings": [ALLOWED, BLOCKED]}]}),
    ("spii_block", {"candidates": [{"finish_reason": "SPII", "finish_message": "personal information"}]}),
    ("safety_block", {"prompt_feedback": {"block_reason": "PROHIBITED_CONTENT"}}),
    ("refused", {"candidates": [{"finish_reason": "STOP", "safety_ratings": [ALLOWED]}]}),
]


@pytest.mark.skipif(not TOOL.exists(), reason="run just setup first")
def test_a_block_shows_its_reason_and_what_happened_next() -> None:
    attempts = ", ".join(
        f"STRUCT('r|0.000-300.000|gemini_3_5_flash_lite' AS part_key, 'r' AS recording_key, {number} AS attempt,"
        + f" '{outcome}' AS outcome, 'from our check' AS detail, 'prompt {number}' AS prompt_name, '' AS transcript,"
        + " '' AS summary, 'en' AS language, FALSE AS forgiven, 0.001 AS gemini_usd,"
        + f" PARSE_JSON('{json.dumps(response)}') AS full_response, CURRENT_TIMESTAMP() AS started_at)"
        for number, (outcome, response) in enumerate(TRIES, 1)
    )
    tables = {
        "recordings": "SELECT 'r' AS recording_key, 'a.mp4' AS file_name, 'gs://a' AS uri, 300.0 AS seconds,"
        + " [0.5] AS speech",
        "attempts": f"SELECT * FROM UNNEST([{attempts}])",
    }
    columns = "prompt_name, kind, finish_reason, block_reason, blocked_categories, message, what_happened_next"
    assert sorted(run_offline(compiled_sql(), tables, columns, "failed_tries"), key=str) == [
        ["prompt 1", "filter", "SAFETY", None, "HARASSMENT", "from our check", "spii_block"],
        ["prompt 2", "filter", "SPII", None, None, "personal information", "safety_block"],
        ["prompt 3", "filter", None, "PROHIBITED_CONTENT", None, "from our check", "refused"],
        ["prompt 4", "refusal", "STOP", None, None, "from our check", "rejected"],
    ]
