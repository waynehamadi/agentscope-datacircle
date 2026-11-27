# agentscope-datacircle

Find the best GTM APIs. We benchmark all the GTM APIs and we put the results on our website.

Our website: https://datacircle.dev

This package gives [AgentScope](https://github.com/agentscope-ai/agentscope) four tools that call Datacircle's public API, https://api.datacircle.dev/v1. You need no key and no account.

| Tool | Gives | Call |
| --- | --- | --- |
| `datacircle_list_apis` | Every GTM API on Datacircle, with the API's slug, number of plans, number of providers and best plan | `GET /apis` |
| `datacircle_best_plans` | One API's plans, sorted by score out of 100, best first. Each plan comes with a rank and a price per 1,000 calls | `GET /apis/{slug}/best` |
| `datacircle_search_plans` | Plans that match a provider or plan name, on all APIs or on one API. You can sort them by score, provider or price | `GET /plans` |
| `datacircle_provider` | The APIs a provider sells, and the provider's rank on each API | `GET /providers/{slug}` |

## Install

```bash
pip install agentscope-datacircle
```

The package works with AgentScope 2 on Python 3.11 or later, and with AgentScope 1.0 on Python 3.10 or later.

## Give the tools to an agent

On AgentScope 2, put the tools in the agent's `Toolkit`:

```python
import asyncio
import os

import agentscope_datacircle
from agentscope.agent import Agent
from agentscope.credential import OpenAICredential
from agentscope.message import UserMsg
from agentscope.model import OpenAIChatModel
from agentscope.tool import Toolkit


async def main():
    agent = Agent(
        name="Friday",
        system_prompt="You help people choose an API.",
        model=OpenAIChatModel(
            credential=OpenAICredential(api_key=os.environ["OPENAI_API_KEY"]),
            model="gpt-4.1",
        ),
        toolkit=Toolkit(tools=agentscope_datacircle.tools()),
    )
    reply = await agent.reply(UserMsg(name="user", content="Which email finder API is best for under $5 per 1,000?"))
    print(reply.get_text_content())


asyncio.run(main())
```

The model picks a tool. The agent runs the tool and gives the model the result. Each tool only reads data, so AgentScope runs it without asking you first, in every permission mode. That includes explore mode.

To add the Datacircle tools to your own tools, list them together: `Toolkit(tools=[Bash(), Read(), *agentscope_datacircle.tools()])`. On AgentScope 2.0.5 or later, you can add them to a toolkit you already have: `await toolkit.add_tool(agentscope_datacircle.tools())`. To give an agent only a few Datacircle tools, list only those: `Toolkit(tools=[agentscope_datacircle.DatacircleBestPlans()])`.

## AgentScope 1.0

On AgentScope 1.0, `register` adds the four tools to a `Toolkit` with `register_tool_function`. A new install of AgentScope 1.0 also needs older mcp and openai packages, and two packages it leaves out, greenlet and tqdm:

```bash
pip install agentscope-datacircle "agentscope<2" "mcp<2" "openai<3.25" greenlet tqdm
```

Then:

```python
import os

import agentscope_datacircle
from agentscope.agent import ReActAgent
from agentscope.formatter import OpenAIChatFormatter
from agentscope.model import OpenAIChatModel
from agentscope.tool import Toolkit

toolkit = Toolkit()
agentscope_datacircle.register(toolkit)

agent = ReActAgent(
    name="Friday",
    sys_prompt="You help people choose an API.",
    model=OpenAIChatModel(model_name="gpt-4.1", api_key=os.environ["OPENAI_API_KEY"]),
    formatter=OpenAIChatFormatter(),
    toolkit=toolkit,
)
```

To put the tools in a tool group of your own, create the group first and give its name: `agentscope_datacircle.register(toolkit, group_name="datacircle")`. Each tool is also an async function that returns a `ToolResponse`, like `agentscope_datacircle.datacircle_best_plans`.

## Call a tool yourself

The functions `list_apis`, `best_plans`, `search_plans` and `provider` return each tool's output as Python dicts:

```python
import agentscope_datacircle

result = agentscope_datacircle.best_plans("email-finder", limit=3)
print(result["plans"][0])
```

## Tool output for the model

Each result is our API's answer as JSON text. Each plan comes with a rank, provider, plan, score, price per 1,000 (`perThousand`, in dollars) and a page on datacircle.dev. That page lists every field.

You can give a provider's name in place of a slug. The tool turns `Bright Data` into `bright-data`.

For an unknown slug, the model gets `{"error": ...}` with a list of every valid slug. The model can then pick a valid slug and call the tool again. The tool checks each value from the model before the API call. For a number out of range, the tool makes no API call. The model gets `{"error": ...}` instead. On AgentScope 2, the tool result's state is then `error`.

## Network

Each tool call makes one HTTPS GET request to https://api.datacircle.dev/v1 and no other network calls. The request holds only the tool's input. The API takes up to 60 calls a minute from one IP address. If the API says to wait, the tool waits up to a minute. The tool waits at most once per call. All plans are in one file at https://datacircle.dev/datacircle.json.

## Links

- Datacircle: https://datacircle.dev
- The API: https://datacircle.dev/api
- The API's spec: https://api.datacircle.dev/v1/openapi.json
- The meaning of each key: https://datacircle.dev/fields

MIT license.
