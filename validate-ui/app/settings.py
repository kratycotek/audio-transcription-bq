"""Where the transcripts are: the same file that Dataform reads."""

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

FILE = Path(__file__).parents[2] / "pipeline/dataform/workflow_settings.yaml"


class Settings(BaseModel):
    project: str = Field(alias="defaultProject")
    location: str = Field(alias="defaultLocation")
    dataset: str = Field(alias="defaultDataset")


def load_settings(file: Path = FILE) -> Settings:
    return Settings.model_validate(yaml.safe_load(file.read_text()))
