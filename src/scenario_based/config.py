"""Settings for a scenario-dialogue run (run_scenario_dialogue.py). The run stops when its calls
have used more than token_limit tokens; per step, pydantic-ai request limits apply on top."""

from __future__ import annotations
from pathlib import Path
from typing import Literal
from pydantic import Field, field_validator
from pydantic_ai.models.openai import OpenAIChatModelSettings
from pydantic_settings import SettingsConfigDict
from src.utils.llm_settings import LLMSettings

MAX_OUTPUT_TOKENS = 65536

class ScenarioDialogueConfig(LLMSettings):
    model_config = SettingsConfigDict(env_prefix="SCENARIO_", env_file=".env", cli_parse_args=True,
                                      cli_kebab_case=True, cli_implicit_flags=True, extra="ignore")

    command: Literal["preview", "run"] = Field(
        default="preview", description="preview lists the dataset without a call; run makes the calls.")
    process: str = Field(default="fracture", description="Process folder name to run.")
    starting_specification_number: int | None = Field(
        default=None, description="Number of the file starting_specifications/<number>.json to start from; "
                                  "none runs every file of the process in turn.")
    output: Path = Field(default=Path("outputs", "scenario_dialogue"), description="Run folder root.")
    resume: Path | None = Field(default=None, description="An earlier run folder whose saved steps are replayed.")
    maximum_rounds: int = Field(default=10, ge=1)
    scenarios_per_round: int = Field(default=5, ge=1, description="Cases shown to the expert per round.")
    generation_requests: int = Field(default=5, ge=1, description="Generator calls allowed per selection step.")
    token_limit: int = Field(default=2_000_000, ge=1,
                             description="No new call starts once the run's calls used this many tokens.")

    @field_validator("resume", mode="before")
    @classmethod
    def empty_resume_is_unset(cls, value: object) -> object:
        return None if value == "" else value

    def model_settings(self) -> OpenAIChatModelSettings:
        return {**super().model_settings(), "max_tokens": MAX_OUTPUT_TOKENS}
