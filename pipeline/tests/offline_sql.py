"""Runs our own SQL on this computer with Google's free tool: no login, no cost."""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import cast

ROOT = Path(__file__).parents[1]
TOOL = ROOT / "tools/.tools/execute_query"
FUNCTIONS = [  # in the order they need each other
    "spoken_words",
    "repeated_share",
    "same_repeats",
    "clock",
    "language_name",
    "answer_lines",
    "write_lines",
    "missing_at_end",
    "longest_gap",
    "answer_signal",
    "answer_transcript",
    "answer_cost",
    "judge_answer",
]


def compiled_sql() -> dict[str, str]:
    tools = ROOT / "tools/node_modules/.bin"
    environment = os.environ | {"PATH": f"{tools}:{os.environ['PATH']}"}  # Dataform needs the Node version in there
    command = [tools / "dataform", "compile", "--json"]
    output = subprocess.run(
        command, cwd=ROOT / "dataform", env=environment, capture_output=True, check=True, text=True
    ).stdout
    graph = cast(dict[str, list[dict[str, object]]], json.loads(output[output.index("{") :]))
    found: dict[str, str] = {}
    for action in graph["tables"] + graph["operations"]:
        name = cast(dict[str, str], action["target"])["name"]
        found[name] = cast(str, action.get("query") or cast(list[str], action["queries"])[0])
    return found


def run_offline(sql: dict[str, str], tables: dict[str, str], columns: str, view: str) -> list[list[str | None]]:
    """These columns of one of our views, with made-up tables in place of the real ones."""
    named = tables | {name: sql[name] for name in ("settings", "prompts", "retries", "part_status", "finished_parts")}
    parts = ", ".join(f"{name} AS ({query}\n)" for name, query in named.items())
    return ask_tool(sql, f"WITH {parts} SELECT TO_JSON_STRING([{columns}]) AS answer FROM ({sql[view]}\n)")


def ask_tool(sql: dict[str, str], select: str) -> list[list[str | None]]:
    """The rows of a query that can use our functions. Its one column, `answer`, is a JSON list."""
    functions = "".join(f"{sql[name]};\n" for name in FUNCTIONS)
    query = functions.replace("CREATE OR REPLACE", "CREATE TEMP") + select
    query = re.sub(r"`df-poc-app-dev\.audio_transcription(?:_bq)?\.(\w+)`", r"\1", query)
    command = [TOOL, "--product_mode=external", "--output_mode=json", "-"]
    done = subprocess.run(command, input=query, capture_output=True, text=True)
    assert "[" in done.stdout, done.stderr[-2000:]
    rows = cast(list[dict[str, str]], json.JSONDecoder().raw_decode(done.stdout[done.stdout.index("[") :])[0])
    return [cast(list[str | None], json.loads(row["answer"])) for row in rows]
