"""AgentScope tools for Datacircle's open API, https://api.datacircle.dev/v1: every GTM API, who is best for each, every
plan and a provider's ranks. No key, no account. https://datacircle.dev

On AgentScope 2: Toolkit(tools=agentscope_datacircle.tools()). On AgentScope 1: agentscope_datacircle.register(toolkit).
list_apis, best_plans, search_plans and provider give each tool's answer as a dict, on either."""

__version__ = "0.1.0"

from agentscope_datacircle._api import DatacircleError
from agentscope_datacircle._plain import NAMES, best_plans, list_apis, provider, search_plans

import importlib.metadata as _metadata

# The installed AgentScope's major version, which tools() and register() are made for.
AGENTSCOPE = int(_metadata.version("agentscope").split(".")[0])

if AGENTSCOPE >= 2:
    from agentscope_datacircle._v2 import (DatacircleBestPlans, DatacircleListApis, DatacircleProvider,
                                           DatacircleSearchPlans, DatacircleTool, register, tools)
else:
    from agentscope_datacircle._v1 import (datacircle_best_plans, datacircle_list_apis, datacircle_provider,
                                           datacircle_search_plans, json_schema, register, tools)
