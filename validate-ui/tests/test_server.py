from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.calls import Call, Decision, TranscriptChanged, read_lines
from app.server import create_app
from app.settings import load_settings

SAVED = datetime(2026, 12, 29, tzinfo=UTC)
TIMED = "[00:00:05] Speaker 1: hello there\n[MISSING 00:10:00 to 00:19:50: this part]\n[01:02:03] [music]"


class FakeCalls:
    def __init__(self, folder: Path) -> None:
        self.folder: Path = folder
        self.decisions: list[Decision] = []

    def all(self) -> list[Call]:
        call = Call(
            file_name="a.mp4", seconds=60, complete=True, summary="About.", saved_at=SAVED, problems="",
            verdict=None, note=None, decided_by=None, lines=read_lines(TIMED),
        )  # fmt: skip
        return [call]

    def recording(self, file_name: str) -> Path:
        file = self.folder / file_name
        if not file.exists():
            raise FileNotFoundError(file_name)
        return file

    def decide(self, decision: Decision) -> None:
        if decision.saved_at != SAVED:
            raise TranscriptChanged
        self.decisions.append(decision)


@pytest.fixture
def calls(tmp_path: Path) -> FakeCalls:
    _ = (tmp_path / "a.mp4").write_bytes(b"0123456789")
    return FakeCalls(tmp_path)


@pytest.fixture
def client(calls: FakeCalls) -> TestClient:
    return TestClient(create_app(calls), base_url="http://localhost")


def decision(**changes: str) -> dict[str, str]:
    return {"file_name": "a.mp4", "saved_at": SAVED.isoformat(), "verdict": "approved", "note": ""} | changes


def test_lines_keep_times_speakers_and_our_notes(client: TestClient) -> None:
    assert client.get("/api/calls").json()[0]["lines"] == [
        {"second": 5, "speaker": "1", "text": "hello there"},
        {"second": None, "speaker": None, "text": "[MISSING 00:10:00 to 00:19:50: this part]"},
        {"second": 3723, "speaker": None, "text": "[music]"},
    ]


def test_a_recording_can_be_played_from_the_middle(client: TestClient) -> None:
    part = client.get("/api/recording", params={"file_name": "a.mp4"}, headers={"Range": "bytes=4-6"})
    assert (part.status_code, part.content) == (206, b"456")
    assert client.get("/api/recording", params={"file_name": "b.mp4"}).status_code == 404


def test_decisions_are_saved(client: TestClient, calls: FakeCalls) -> None:
    assert client.post("/api/decisions", json=decision()).status_code == 204
    assert client.post("/api/decisions", json=decision(verdict="rejected", note=" wrong names ")).status_code == 204
    assert [(d.verdict, d.note) for d in calls.decisions] == [("approved", ""), ("rejected", "wrong names")]


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (decision(verdict="rejected", note=" "), 422),
        (decision(verdict="maybe"), 422),
        (decision(saved_at="2026-12-28T00:00:00Z"), 409),
    ],
)
def test_other_decisions_are_refused(client: TestClient, calls: FakeCalls, body: dict[str, str], status: int) -> None:
    assert client.post("/api/decisions", json=body).status_code == status
    assert not calls.decisions


def test_other_websites_get_nothing(client: TestClient) -> None:
    assert client.get("/api/calls", headers={"Host": "evil.example"}).status_code == 400


def test_settings_come_from_dataform() -> None:
    assert load_settings().dataset == "audio_transcription_bq"
