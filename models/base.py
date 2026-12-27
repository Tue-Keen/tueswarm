"""What every agent reply has in common."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, field_validator

from models.claim import ClaimCategory


class AgentOutput(BaseModel):
    """Base for model replies: unknown keys are ignored, nulls fall back to defaults."""

    model_config = ConfigDict(extra="ignore")

    @field_validator("*", mode="before")
    @classmethod
    def _null_to_default(cls, value, info):
        if value is None:
            field = cls.model_fields[info.field_name]
            if not field.is_required():
                return field.get_default(call_default_factory=True)
        return value


def _known_category(value):
    """A label the model made up means only that no special category was chosen."""
    return value if value in set(ClaimCategory) else ClaimCategory.GENERAL


Category = Annotated[ClaimCategory, BeforeValidator(_known_category)]
