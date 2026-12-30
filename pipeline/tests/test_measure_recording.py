"""The Python that BigQuery runs to measure a recording, on files made here."""

import json
import re
import wave
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

SQL = Path(__file__).parents[1] / "dataform/definitions/functions/measure_recording.sqlx"
RATE = 16_000
type Measure = Callable[[str, float], str]


@pytest.fixture(scope="module")
def measure() -> Measure:
    source = re.search(r"AS r'''(.*)'''", SQL.read_text(), re.S)
    assert source
    names: dict[str, object] = {}
    exec(source[1], names)
    return cast(Measure, names["measure_recording"])


def test_length_and_silence(measure: Measure, tmp_path: Path) -> None:
    quiet = tmp_path / "quiet.wav"
    with wave.open(str(quiet), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(bytes(2 * 60 * RATE))
    found = json.loads(measure(quiet.as_uri(), 0.5))
    assert found["seconds"] == pytest.approx(60, abs=0.1)
    assert found["speech"] == [0, 0, 0]  # one for each 25 seconds


def test_a_broken_file_is_reported(measure: Measure, tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp4"
    _ = broken.write_bytes(b"not a recording")
    assert "error" in json.loads(measure(broken.as_uri(), 0.5))
