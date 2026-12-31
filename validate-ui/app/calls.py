"""Reads calls from BigQuery, fetches their recordings, and saves what a person decided."""

import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from google.cloud import bigquery, storage
from pydantic import BaseModel, model_validator

from app.settings import Settings

LINE = re.compile(r"\[(\d+):(\d+):(\d+)\] (?:Speaker (\d+): )?(.*)")

# Only calls with times can be followed while listening. A decision about an older transcript doesn't count,
# but its notes are shown, so nobody has to write them again.
CALLS = """
SELECT t.file_name, r.seconds, t.complete, t.summary, t.timed_transcript, t.finished_at AS saved_at,
  c.problems, IF(d.is_current, d.verdict, NULL) AS verdict, IF(d.is_current, d.note, NULL) AS note,
  IF(d.is_current, d.validated_by, NULL) AS decided_by,
  IF(d.is_current, NULL, d.verdict) AS earlier_verdict, IF(d.is_current, NULL, d.note) AS earlier_note,
  IF(d.is_current, NULL, d.validated_by) AS earlier_by
FROM results t
JOIN recordings r USING (recording_key)
JOIN transcript_checks c ON c.file_name = t.file_name
LEFT JOIN (
  SELECT v.*, v.transcript_saved_at = saved.finished_at AS is_current
  FROM validations v JOIN results saved ON saved.file_name = v.file_name
  WHERE v.method = 'person'
  QUALIFY ROW_NUMBER() OVER (PARTITION BY v.file_name ORDER BY v.validated_at DESC) = 1
) d ON d.file_name = t.file_name
WHERE t.timed_transcript IS NOT NULL
ORDER BY t.file_name
"""


class Line(BaseModel):
    second: int | None  # None for our own notes, such as [MISSING ...]
    speaker: str | None
    text: str


class Call(BaseModel):
    file_name: str
    seconds: float
    complete: bool
    summary: str | None
    saved_at: datetime
    problems: str
    verdict: str | None
    note: str | None
    decided_by: str | None
    earlier_verdict: str | None = None  # the last decision, if it was about an older transcript
    earlier_note: str | None = None
    earlier_by: str | None = None
    lines: list[Line]


class Decision(BaseModel):
    file_name: str
    saved_at: datetime  # which transcript the person was looking at
    verdict: Literal["approved", "rejected"]
    note: str = ""

    @model_validator(mode="after")
    def reason_for_rejecting(self) -> "Decision":
        self.note = self.note.strip()
        if self.verdict == "rejected" and not self.note:
            raise ValueError("Say what is wrong before rejecting")
        return self


class TranscriptChanged(Exception):
    """A run replaced the transcript while someone was listening."""


class Calls(Protocol):
    def all(self) -> list[Call]: ...
    def recording(self, file_name: str) -> Path: ...
    def decide(self, decision: Decision) -> None: ...


def read_lines(timed_transcript: str) -> list[Line]:
    lines: list[Line] = []
    for text in timed_transcript.splitlines():
        if match := LINE.fullmatch(text):
            hours, minutes, seconds = (int(part) for part in match.groups()[:3])
            lines.append(Line(second=hours * 3600 + minutes * 60 + seconds, speaker=match[4], text=match[5]))
        elif text.strip():
            lines.append(Line(second=None, speaker=None, text=text))
    return lines


class GoogleCalls:
    """The real calls. Recordings are kept in `folder` while the page is open."""

    def __init__(self, settings: Settings, folder: Path) -> None:
        self._dataset = bigquery.DatasetReference(settings.project, settings.dataset)
        self._bigquery = bigquery.Client(settings.project, location=settings.location)
        self._storage = storage.Client(settings.project)
        self._folder = folder

    def all(self) -> list[Call]:
        rows = [dict(row.items()) for row in self._query(CALLS)]
        return [Call.model_validate(row | {"lines": read_lines(row["timed_transcript"])}) for row in rows]

    def recording(self, file_name: str) -> Path:
        copy = self._folder / f"{hashlib.sha256(file_name.encode()).hexdigest()}.mp4"
        if not copy.exists():
            rows = self._query(
                "SELECT uri FROM recordings JOIN results USING (recording_key) WHERE results.file_name = @file",
                file=file_name,
            )
            if not rows:
                raise FileNotFoundError(file_name)
            partial = copy.with_suffix(".download")
            storage.Blob.from_uri(str(rows[0]["uri"]), self._storage).download_to_filename(str(partial))
            _ = partial.replace(copy)
        return copy

    def decide(self, decision: Decision) -> None:
        now = self._query("SELECT finished_at FROM results WHERE file_name = @file", file=decision.file_name)
        if not now or now[0]["finished_at"] != decision.saved_at:
            raise TranscriptChanged
        _ = self._query(
            "CALL save_decision(@file, @verdict, @note)",
            file=decision.file_name,
            verdict=decision.verdict,
            note=decision.note,
        )

    def _query(self, sql: str, **values: str) -> list[bigquery.Row]:
        parameters = [bigquery.ScalarQueryParameter(name, "STRING", value) for name, value in values.items()]
        config = bigquery.QueryJobConfig(default_dataset=self._dataset, query_parameters=parameters)
        return list(self._bigquery.query_and_wait(sql, job_config=config))
