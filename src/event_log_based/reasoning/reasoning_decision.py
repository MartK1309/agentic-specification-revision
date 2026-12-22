"""Output schema for reasoning and the action names."""
from __future__ import annotations
from enum import StrEnum
from typing import Self
from pydantic import BaseModel, ConfigDict, Field, model_validator

# The enum description is also part of the output tool schema.
class ActionType(StrEnum):
    """Action to take on the constraint."""
    KEEP = "keep"
    RELAX = "relax"
    STRICTER = "stricter"
    REMOVE = "remove"

def check_option_indices(action: str | None, relax_index: int | None,
                          stricter_index: int | None) -> None:
    """Require the index that matches the action and forbid every other index."""
    if action == "relax":
        if relax_index is None or relax_index < 0:
            raise ValueError("relax requires a non-negative chosen_relax_index")
        if stricter_index is not None:
            raise ValueError("chosen_stricter_index is not allowed when relax is chosen")
    elif action == "stricter":
        if stricter_index is None or stricter_index < 0:
            raise ValueError("stricter requires a non-negative chosen_stricter_index")
        if relax_index is not None:
            raise ValueError("chosen_relax_index is not allowed when stricter is chosen")
    elif relax_index is not None or stricter_index is not None:
        raise ValueError("no index is allowed when the chosen action is 'keep' or 'remove'")

class RecommendationDecision(BaseModel):
    """A recommendation plus a review flag.

    The recommendation is mandatory, so a unit the evidence does not settle still carries
    the model's best judgement. uncertain is the separate signal that the supplied evidence
    does not settle the rule, which is what a reviewer acts on.
    """
    model_config = ConfigDict(frozen=True)
    rationale: str = Field(description="Step-by-step reasoning explaining the recommendation and, where the evidence falls short, what it leaves open.")
    action: ActionType = Field(description="The recommended action on the constraint. Always required.")
    uncertain: bool = Field(description="True when the supplied evidence does not settle which reading of the constraint is right.")
    chosen_relax_index: int | None = Field(default=None, description="The index of the weaker option to use, if action is 'relax'.")
    chosen_stricter_index: int | None = Field(default=None, description="The index of the stronger option to use, if action is 'stricter'.")

    @model_validator(mode="after")
    def index_matches_action(self) -> Self:
        check_option_indices(self.action, self.chosen_relax_index, self.chosen_stricter_index)
        return self
