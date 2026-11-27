"""The four tools for AgentScope 1: async tool functions giving a ToolResponse, which register(toolkit) adds to a
Toolkit by its register_tool_function, with their JSON schemas, beside an app's own, for a ReActAgent.

A function's docstring is the schema AgentScope 1 reads when the function is registered alone. A call runs the API's
one HTTPS GET in a thread and gives the model the answer as JSON text; a refusal (an unknown slug, a number out of
range, the API out of reach) is {"error": ...}, so the model can call again."""

import asyncio
import copy
from typing import Any, Callable, Dict, List, Optional

from agentscope.message import TextBlock
from agentscope.tool import ToolResponse

from agentscope_datacircle import _plain


async def _respond(name: str, args: Dict[str, Any]) -> ToolResponse:
    text, _ = await asyncio.to_thread(_plain.answer, name, args)
    return ToolResponse(content=[TextBlock(type="text", text=text)])


async def datacircle_list_apis(query: Optional[str] = None, limit: Optional[int] = None) -> ToolResponse:
    return await _respond("datacircle_list_apis", {"query": query, "limit": limit})


async def datacircle_best_plans(slug: str, limit: Optional[int] = None) -> ToolResponse:
    return await _respond("datacircle_best_plans", {"slug": slug, "limit": limit})


async def datacircle_search_plans(api: Optional[str] = None, query: Optional[str] = None, sort: Optional[str] = None,
                                  limit: Optional[int] = None, offset: Optional[int] = None) -> ToolResponse:
    return await _respond("datacircle_search_plans", {"api": api, "query": query, "sort": sort, "limit": limit,
                                                      "offset": offset})


async def datacircle_provider(slug: str) -> ToolResponse:
    return await _respond("datacircle_provider", {"slug": slug})


FUNCTIONS: List[Callable[..., Any]] = [datacircle_list_apis, datacircle_best_plans, datacircle_search_plans,
                                       datacircle_provider]
_TYPES = {"string": "str", "integer": "int"}

for _function in FUNCTIONS:
    _description, _schema, _ = _plain.TOOLS[_function.__name__]
    _function.__doc__ = _description + "\n\nArgs:\n" + "".join(
        f"    {key} (`{_TYPES[spec['type']]}`{'' if key in _schema['required'] else ', optional'}):\n"
        f"        {spec['description']}\n" for key, spec in _schema["properties"].items())


def json_schema(name: str) -> Dict[str, Any]:
    """A tool's schema as AgentScope 1's register_tool_function takes it."""
    description, schema, _ = _plain.TOOLS[name]
    return {"type": "function", "function": {"name": name, "description": description,
                                             "parameters": copy.deepcopy(schema)}}


def tools() -> List[Callable[..., Any]]:
    """The four tool functions."""
    return list(FUNCTIONS)


def register(toolkit: Any, group_name: str = "basic") -> None:
    """Adds the four tools to an AgentScope 1 Toolkit, in its basic group (always active) or in group_name, a group
    made with toolkit.create_tool_group first."""
    for function in FUNCTIONS:
        toolkit.register_tool_function(function, group_name=group_name, json_schema=json_schema(function.__name__))
