"""The four tools for AgentScope 2: ToolBase objects for a Toolkit's tools (Toolkit(tools=tools()), or
await toolkit.add_tool(tools()) on a toolkit that exists), beside an app's own tools, for an Agent's ReAct loop.

Each is read-only, so the permission engine allows it in every mode, explore mode too, and its check_permissions allows
it too, so no user is asked to confirm a call. A call runs the API's one HTTPS GET in a thread and gives the model the
answer as JSON text in a ToolChunk; a refusal (an unknown slug, a number out of range, the API out of reach) is
{"error": ...} in a ToolChunk whose state is error, so the model can call again."""

import asyncio
import copy
from typing import Any, List

from agentscope.message import TextBlock, ToolResultState
from agentscope.permission import PermissionBehavior, PermissionDecision
from agentscope.tool import ToolBase, ToolChunk

from agentscope_datacircle import _plain


class DatacircleTool(ToolBase):
    """One call of Datacircle's open API: its name, description and input_schema are the model's, its call the API's."""

    is_concurrency_safe = True
    is_read_only = True

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.input_schema = copy.deepcopy(type(self).input_schema)

    async def check_permissions(self, *args: Any, **kwargs: Any) -> PermissionDecision:
        return PermissionDecision(behavior=PermissionBehavior.ALLOW,
                                  message=f"{self.name} only reads Datacircle's open API.")

    async def call(self, **kwargs: Any) -> ToolChunk:
        kwargs.pop("_agent_state", None)
        text, ok = await asyncio.to_thread(_plain.answer, self.name, kwargs)
        if ok:
            return ToolChunk(content=[TextBlock(text=text)])
        return ToolChunk(content=[TextBlock(text=text)], state=ToolResultState.ERROR)

    if not hasattr(ToolBase, "call"):  # AgentScope 2.0.0 calls a tool's __call__, later ones its call
        async def __call__(self, **kwargs: Any) -> ToolChunk:
            return await self.call(**kwargs)


def _tool(name: str, class_name: str) -> type:
    description, schema, _ = _plain.TOOLS[name]
    return type(class_name, (DatacircleTool,), {"name": name, "description": description, "input_schema": schema,
                                                "__doc__": description, "__module__": __name__})


DatacircleListApis = _tool("datacircle_list_apis", "DatacircleListApis")
DatacircleBestPlans = _tool("datacircle_best_plans", "DatacircleBestPlans")
DatacircleSearchPlans = _tool("datacircle_search_plans", "DatacircleSearchPlans")
DatacircleProvider = _tool("datacircle_provider", "DatacircleProvider")
CLASSES = [DatacircleListApis, DatacircleBestPlans, DatacircleSearchPlans, DatacircleProvider]


def tools() -> List[DatacircleTool]:
    """The four tools, new objects each time, for Toolkit(tools=[...]) or toolkit.add_tool(...)."""
    return [cls() for cls in CLASSES]


def register(toolkit: Any, group_name: str = "basic") -> None:
    raise TypeError("AgentScope 2 takes tools in Toolkit(tools=...) or await toolkit.add_tool(...): "
                    "give it agentscope_datacircle.tools()")
