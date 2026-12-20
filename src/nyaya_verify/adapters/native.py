"""Native adapter: the agent already emits the Nyaya argument contract."""
from __future__ import annotations

from ..core.model import Argument, Case
from .base import AgentOutput, register_adapter


@register_adapter
class NativeAdapter:
    name = "native"

    def to_argument(self, output: AgentOutput, case: Case) -> Argument:
        payload = dict(output.payload)
        payload.setdefault("case_id", case.id)
        return Argument.model_validate(payload)
