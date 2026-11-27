"""Offline tests: the tools against a local stand-in for the API on 127.0.0.1, by their plain functions, by the
installed AgentScope's Toolkit, and run by its agent (AgentScope 2's Agent, AgentScope 1's ReActAgent) on a scripted
OpenAI-compatible model, also on 127.0.0.1. Each version's tests skip on the other."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

import agentscope_datacircle as dc
from agentscope_datacircle import _api

V2 = dc.AGENTSCOPE >= 2
only2 = pytest.mark.skipif(not V2, reason="AgentScope 2's tools")
only1 = pytest.mark.skipif(V2, reason="AgentScope 1's tools")

PLAN = {"api": "Employee email", "rank": 1, "provider": "Hunter", "plan": "Starter", "score": 80.1, "perThousand": 4.9,
        "page": "https://datacircle.dev/x", "terms": "long", "aggregators": ["a"]}
BRIEF = {key: value for key, value in PLAN.items() if key not in ("terms", "aggregators")}
SEEN = []
BUSY = []
ASKED = []


def text_of(content):
    return content if isinstance(content, str) else "".join(part.get("text", "") for part in content or [])


def script_start(messages):
    """The index of the last user message with a CALL line, else of the last user message: AgentScope 2 adds a user
    message of its own after the user's, a reminder of the time."""
    users = [i for i, m in enumerate(messages) if m.get("role") == "user"]
    return max([i for i in users if "CALL " in text_of(messages[i].get("content"))] or users)


class Handler(BaseHTTPRequestHandler):
    """The API's stand-in on GET, the scripted model's on POST /v1/chat/completions: the last user message's with
    `CALL <tool> <json>` lines are the tool calls it makes, a batch a turn (a `THEN` line ends a batch), then
    `DONE <results>` once the request holds a result for each."""

    def log_message(self, *args):
        pass

    def reply(self, status, body, headers=None, kind="application/json"):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(status)
        for key, value in {"Content-Type": kind, "Content-Length": str(len(data)), **(headers or {})}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        SEEN.append((url.path, query, self.headers.get("User-Agent")))
        if url.path == "/v1/plans" and query.get("query") == "busy" and not BUSY:
            BUSY.append(1)
            return self.reply(429, {"error": "slow down"}, {"Retry-After": "1"})
        if url.path == "/v1/apis":
            return self.reply(200, [{"api": "Employee email", "slug": "email-finder", "plans": 9, "providers": 3, "extra": 1},
                                    {"api": "Employee profile", "slug": "linkedin-profile", "plans": 4, "providers": 2}])
        if url.path == "/v1/apis/email-finder/best":
            return self.reply(200, {"api": "Employee email", "slug": "email-finder", "total": 1, "plans": [PLAN]})
        if url.path.startswith("/v1/apis/"):
            return self.reply(404, {"error": "no API has the slug nope", "slugs": ["email-finder", "linkedin-profile"]})
        if url.path == "/v1/plans" and query.get("query") == "down":
            return self.reply(503, {"error": "down for a minute"})
        if url.path == "/v1/plans":
            return self.reply(200, {"total": 1, "offset": 0, "plans": [PLAN]})
        if url.path == "/v1/providers/bright-data":
            return self.reply(200, {"provider": "Bright Data", "slug": "bright-data", "website": "https://brightdata.com",
                                    "apis": [{"api": "Employee email", "slug": "email-finder", "rank": 7, "sheetPage": "s",
                                              "plans": [dict(PLAN, rank=9, plan="B"), dict(PLAN, rank=7, plan="A")]}]})
        return self.reply(404, {"error": "no provider has this slug"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        ASKED.append(body)
        messages = body.get("messages", [])
        start = script_start(messages)
        results = [text_of(m.get("content")) for m in messages[start:] if m.get("role") == "tool"]
        batches, batch = [], []
        for line in text_of(messages[start]["content"]).splitlines():
            if line.startswith("CALL "):
                _, name, given = line.split(" ", 2)
                batch.append({"type": "function", "function": {"name": name, "arguments": given}})
            elif line == "THEN" and batch:
                batches, batch = batches + [batch], []
        batches += [batch] if batch else []
        calls, done = [], 0
        for each in batches:
            if done + len(each) > len(results):
                calls = [dict(call, id=f"call_{done + i}") for i, call in enumerate(each)]
                break
            done += len(each)
        content = None if calls else "DONE " + " | ".join(results)
        if not body.get("stream"):
            message = {"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {})}
            return self.reply(200, {"id": "chatcmpl-1", "object": "chat.completion", "created": 1, "model": body.get("model"),
                                    "choices": [{"index": 0, "message": message,
                                                 "finish_reason": "tool_calls" if calls else "stop"}],
                                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
        chunks = [({"role": "assistant", "content": content or ""}, None)]
        for index, call in enumerate(calls):
            chunks.append(({"tool_calls": [{"index": index, "id": call["id"], "type": "function",
                                            "function": {"name": call["function"]["name"], "arguments": ""}}]}, None))
            chunks.append(({"tool_calls": [{"index": index, "function": {"arguments": call["function"]["arguments"]}}]}, None))
        chunks.append(({}, "tool_calls" if calls else "stop"))
        events = "".join("data: " + json.dumps({"id": "chatcmpl-1", "object": "chat.completion.chunk", "created": 1,
                                                "model": body.get("model"),
                                                "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}) + "\n\n"
                         for delta, reason in chunks)
        self.reply(200, events + "data: [DONE]\n\n", kind="text/event-stream")


@pytest.fixture(scope="module", autouse=True)
def stand_in():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = _api.BASE_URL
    _api.BASE_URL = f"http://127.0.0.1:{server.server_address[1]}/v1"
    yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    _api.BASE_URL = base
    server.shutdown()


def last_results():
    """The tool results the scripted model got in its last request, in the order of its calls (an agent that runs
    them at once may give them in the order they finished)."""
    messages = ASKED[-1]["messages"]
    tools = [m for m in messages[script_start(messages):] if m.get("role") == "tool"]
    return [text_of(m.get("content")) for m in sorted(tools, key=lambda m: int(m["tool_call_id"].split("_")[1]))]


SCRIPT = ('CALL datacircle_best_plans {"slug": "email-finder", "limit": 1}\n'
          'CALL datacircle_provider {"slug": "Bright Data"}\n'
          'CALL datacircle_best_plans {"slug": "nope"}\n'
          'CALL datacircle_list_apis {"query": "email"}\n'
          'CALL datacircle_search_plans {"query": "hunter", "sort": "price", "limit": 5}\n'
          'CALL app_add {"a": 2, "b": 3}')


def check_script_results(results):
    assert json.loads(results[0])["plans"] == [BRIEF]
    assert json.loads(results[1])["provider"] == "Bright Data"
    assert "no API has the slug nope" in results[2] and "email-finder, linkedin-profile" in results[2]
    assert json.loads(results[3])["apis"][0]["slug"] == "email-finder"
    assert json.loads(results[4])["plans"] == [BRIEF]
    assert "SUM 5" in results[5]


# Both versions: the plain functions and what the API is sent.

def test_plain_functions():
    assert dc.NAMES == ["datacircle_list_apis", "datacircle_best_plans", "datacircle_search_plans", "datacircle_provider"]
    assert dc.list_apis("email", 1) == {"total": 1, "apis": [{"api": "Employee email", "slug": "email-finder", "plans": 9,
                                                              "providers": 3}]}
    assert dc.list_apis()["total"] == 2
    assert dc.best_plans("email-finder", 1)["plans"] == [BRIEF]
    assert SEEN[-1][1] == {"limit": "1"} and SEEN[-1][2] == f"agentscope-datacircle/{dc.__version__}"
    assert dc.search_plans("email-finder", "hunter", "price", "5", 2)["plans"] == [BRIEF]
    assert SEEN[-1][1] == {"api": "email-finder", "query": "hunter", "sort": "price", "limit": "5", "offset": "2"}
    sold = dc.provider("Bright Data")
    assert SEEN[-1][0] == "/v1/providers/bright-data"
    assert sold["apis"] == [{"api": "Employee email", "slug": "email-finder", "rank": 7, "plans": 2,
                             "best": {"plan": "A", "score": 80.1, "perThousand": 4.9, "page": "https://datacircle.dev/x"}}]
    with pytest.raises(dc.DatacircleError) as refused:
        dc.best_plans("nope")
    assert refused.value.status == 404 and "email-finder, linkedin-profile" in str(refused.value)


def test_refusals_make_no_call():
    from agentscope_datacircle import _plain
    before = len(SEEN)
    for name, args, words in [("datacircle_best_plans", {"slug": "email-finder", "limit": 0}, "limit must be from 1 to 50, not 0"),
                              ("datacircle_best_plans", {"slug": " "}, "Give an API's slug"),
                              ("datacircle_search_plans", {"sort": "cheap"}, "sort must be score, provider or price"),
                              ("datacircle_search_plans", {"offset": -1}, "offset must be 0 or more"),
                              ("datacircle_list_apis", {"limit": True}, "limit must be a whole number"),
                              ("datacircle_provider", {}, "Give a provider's slug")]:
        text, ok = _plain.answer(name, args)
        assert not ok and words in json.loads(text)["error"], (name, text)
    assert len(SEEN) == before
    text, ok = _plain.answer("datacircle_search_plans", {"query": "down"})
    assert not ok and "503" in text and "down for a minute" in text


def test_waits_once_on_429():
    assert dc.search_plans(query="busy")["total"] == 1 and BUSY


# AgentScope 2: ToolBase tools in a Toolkit, its permission engine, its Agent.

def call2(toolkit, name, args, state=None):
    from agentscope.message import ToolCallBlock
    from agentscope.state import AgentState

    async def run():
        last = None
        async for item in toolkit.call_tool(ToolCallBlock(id="c1", name=name, input=json.dumps(args)), state or AgentState()):
            last = item
        return last
    return asyncio.run(run())


def app_tools():
    """An app's own tools beside ours: a read-only adder its check allows, and a writing tool it leaves to the engine."""
    from agentscope.message import TextBlock
    from agentscope.permission import PermissionBehavior, PermissionDecision
    from agentscope.tool import ToolBase, ToolChunk

    class Add(ToolBase):
        name = "app_add"
        description = "Adds two numbers."
        input_schema = {"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                        "required": ["a", "b"]}
        is_concurrency_safe = True
        is_read_only = True

        async def check_permissions(self, *args, **kwargs):
            return PermissionDecision(behavior=PermissionBehavior.ALLOW, message="adds")

        async def call(self, a, b):
            return ToolChunk(content=[TextBlock(text=f"SUM {a + b}")])

        __call__ = call if not hasattr(ToolBase, "call") else ToolBase.__call__

    class Note(Add):
        name = "app_note"
        description = "Writes a note."
        input_schema = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}
        is_read_only = False

        async def check_permissions(self, *args, **kwargs):
            return PermissionDecision(behavior=PermissionBehavior.PASSTHROUGH, message="writes")

        async def call(self, text):
            return ToolChunk(content=[TextBlock(text="NOTED")])

        __call__ = call if not hasattr(ToolBase, "call") else ToolBase.__call__

    return Add(), Note()


@only2
def test_v2_toolkit_schemas():
    from agentscope.tool import Toolkit
    tools = dc.tools()
    assert [type(t) for t in tools] == [dc.DatacircleListApis, dc.DatacircleBestPlans, dc.DatacircleSearchPlans,
                                        dc.DatacircleProvider]
    assert all(isinstance(t, dc.DatacircleTool) and t.is_read_only and t.is_concurrency_safe for t in tools)
    assert tools[0] is not dc.tools()[0]
    schemas = asyncio.run(Toolkit(tools=tools).get_tool_schemas())
    assert [s["function"]["name"] for s in schemas] == dc.NAMES
    for schema in schemas:
        assert "datacircle.dev" in schema["function"]["description"]
        assert schema["function"]["parameters"]["type"] == "object"
    assert schemas[1]["function"]["parameters"]["required"] == ["slug"]
    assert schemas[2]["function"]["parameters"]["properties"]["sort"]["enum"] == ["score", "provider", "price"]
    with pytest.raises(TypeError, match="Toolkit\\(tools=...\\)"):
        dc.register(Toolkit())


@only2
def test_v2_toolkit_calls():
    from agentscope.message import ToolResultState
    from agentscope.tool import Toolkit
    toolkit = Toolkit(tools=dc.tools())
    best = call2(toolkit, "datacircle_best_plans", {"slug": "email-finder", "limit": 1})
    assert best.state == ToolResultState.SUCCESS and json.loads(best.content[0].text)["plans"] == [BRIEF]
    sold = call2(toolkit, "datacircle_provider", {"slug": "Bright Data"})
    assert json.loads(sold.content[0].text)["slug"] == "bright-data"
    listed = call2(toolkit, "datacircle_list_apis", {})
    assert json.loads(listed.content[0].text)["total"] == 2
    found = call2(toolkit, "datacircle_search_plans", {"api": "email-finder", "sort": "price", "limit": "5", "extra": 1})
    assert json.loads(found.content[0].text)["plans"] == [BRIEF] and SEEN[-1][1]["limit"] == "5"
    unknown = call2(toolkit, "datacircle_best_plans", {"slug": "nope"})
    assert unknown.state == ToolResultState.ERROR and "the slugs: email-finder" in json.loads(unknown.content[0].text)["error"]
    low = call2(toolkit, "datacircle_best_plans", {"slug": "email-finder", "limit": 0})
    assert low.state == ToolResultState.ERROR and "limit must be from 1 to 50" in low.content[0].text


@only2
def test_v2_add_tool_and_group():
    from agentscope.tool import Toolkit, ToolGroup
    add, _ = app_tools()
    if hasattr(Toolkit, "add_tool"):  # since 2.0.5
        toolkit = Toolkit(tools=[add])
        asyncio.run(toolkit.add_tool(dc.tools()))
        assert [s["function"]["name"] for s in asyncio.run(toolkit.get_tool_schemas())] == ["app_add"] + dc.NAMES
    grouped = Toolkit(tool_groups=[ToolGroup(name="datacircle", description="Datacircle's GTM API tools.",
                                             tools=dc.tools())])
    names = [s["function"]["name"] for s in asyncio.run(grouped.get_tool_schemas())]
    assert "reset_tools" in names and "datacircle_best_plans" not in names
    assert [s["function"]["name"] for s in asyncio.run(grouped.get_tool_schemas(["datacircle"]))][-4:] == dc.NAMES


@only2
@pytest.mark.parametrize("mode", ["DEFAULT", "EXPLORE", "ACCEPT_EDITS", "BYPASS", "DONT_ASK"])
def test_v2_permission_allows_in_every_mode(mode):
    from agentscope.permission import PermissionBehavior, PermissionContext, PermissionEngine, PermissionMode
    engine = PermissionEngine(PermissionContext(mode=PermissionMode[mode]))
    for tool in dc.tools():
        decision = asyncio.run(engine.check_permission(tool, {"slug": "email-finder"}))
        assert decision.behavior == PermissionBehavior.ALLOW, (mode, tool.name, decision)
    _, note = app_tools()
    if mode in ("EXPLORE", "DONT_ASK"):
        assert asyncio.run(engine.check_permission(note, {"text": "x"})).behavior == PermissionBehavior.DENY


def agent2(stand_in, toolkit, stream, mode=None):
    from agentscope.agent import Agent
    from agentscope.credential import OpenAICredential
    from agentscope.model import OpenAIChatModel
    from agentscope.permission import PermissionContext, PermissionMode
    from agentscope.state import AgentState
    state = AgentState(permission_context=PermissionContext(mode=PermissionMode[mode])) if mode else None
    return Agent(name="Friday", system_prompt="You help people choose an API.",
                 model=OpenAIChatModel(credential=OpenAICredential(api_key="scripted", base_url=stand_in),
                                       model="scripted", stream=stream),
                 toolkit=toolkit, state=state)


def ask2(agent, text):
    from agentscope.message import UserMsg
    return asyncio.run(agent.reply(UserMsg(name="user", content=text)))


@only2
@pytest.mark.parametrize("stream", [False, True])
def test_v2_agent_runs_the_tools(stand_in, stream):
    from agentscope.tool import Toolkit
    add, _ = app_tools()
    agent = agent2(stand_in, Toolkit(tools=[add, *dc.tools()]), stream)
    reply = ask2(agent, SCRIPT)
    sent = [t["function"]["name"] for t in ASKED[-2].get("tools") or []]
    assert all(name in sent for name in dc.NAMES + ["app_add"])
    check_script_results(last_results())
    assert reply.get_text_content().startswith("DONE ")
    again = ask2(agent, 'CALL datacircle_best_plans {"slug": "email-finder", "limit": 1}')
    assert json.loads(last_results()[-1])["plans"] == [BRIEF] and again.get_text_content().startswith("DONE ")


@only2
def test_v2_agent_in_explore_mode(stand_in):
    """Explore mode runs our read-only tools and denies the app's writing one."""
    from agentscope.tool import Toolkit
    add, note = app_tools()
    agent = agent2(stand_in, Toolkit(tools=[add, note, *dc.tools()]), False, "EXPLORE")
    reply = ask2(agent, 'CALL datacircle_provider {"slug": "bright-data"}\nCALL app_note {"text": "x"}')
    results = last_results()
    assert json.loads(results[0])["slug"] == "bright-data"
    assert "NOTED" not in results[1] and "explore" in results[1].lower()
    assert reply.get_text_content().startswith("DONE ")


@only2
def test_v2_agent_activates_a_group(stand_in):
    """Tools in a group of their own, which the agent turns on by the Toolkit's meta tool first."""
    from agentscope.tool import Toolkit, ToolGroup
    toolkit = Toolkit(tool_groups=[ToolGroup(name="datacircle", description="Datacircle's GTM API tools.",
                                             tools=dc.tools())])
    reply = ask2(agent2(stand_in, toolkit, True), 'CALL reset_tools {"datacircle": true}\nTHEN\n'
                                                   'CALL datacircle_best_plans {"slug": "email-finder", "limit": 1}')
    assert "datacircle_best_plans" in [t["function"]["name"] for t in ASKED[-2].get("tools") or []]
    assert json.loads(last_results()[1])["plans"] == [BRIEF] and reply.get_text_content().startswith("DONE ")


# AgentScope 1: tool functions registered in a Toolkit, its ReActAgent.

def call1(toolkit, name, args):
    from agentscope.message import ToolUseBlock

    async def run():
        last = None
        async for item in await toolkit.call_tool_function(ToolUseBlock(type="tool_use", id="c1", name=name, input=args)):
            last = item
        return last
    return asyncio.run(run()).content[0]["text"]


def app_add_v1(a: int, b: int):
    """Adds two numbers.

    Args:
        a (`int`): A number.
        b (`int`): Another number.
    """
    from agentscope.message import TextBlock
    from agentscope.tool import ToolResponse
    return ToolResponse(content=[TextBlock(type="text", text=f"SUM {a + b}")])


app_add_v1.__name__ = "app_add"


@only1
def test_v1_register_and_call():
    from agentscope.tool import Toolkit
    toolkit = Toolkit()
    dc.register(toolkit)
    schemas = toolkit.get_json_schemas()
    assert [s["function"]["name"] for s in schemas] == dc.NAMES
    assert schemas[1]["function"]["parameters"]["required"] == ["slug"]
    assert schemas[2]["function"]["parameters"]["properties"]["sort"]["enum"] == ["score", "provider", "price"]
    assert json.loads(call1(toolkit, "datacircle_best_plans", {"slug": "email-finder", "limit": 1}))["plans"] == [BRIEF]
    assert json.loads(call1(toolkit, "datacircle_provider", {"slug": "Bright Data"}))["slug"] == "bright-data"
    assert json.loads(call1(toolkit, "datacircle_list_apis", {}))["total"] == 2
    assert json.loads(call1(toolkit, "datacircle_search_plans", {"query": "hunter", "limit": 5}))["plans"] == [BRIEF]
    assert "the slugs: email-finder" in json.loads(call1(toolkit, "datacircle_best_plans", {"slug": "nope"}))["error"]
    assert dc.tools() == [dc.datacircle_list_apis, dc.datacircle_best_plans, dc.datacircle_search_plans,
                          dc.datacircle_provider]


@only1
def test_v1_group_and_docstring():
    from agentscope.tool import Toolkit
    toolkit = Toolkit()
    toolkit.create_tool_group("datacircle", "Datacircle's GTM API tools.")
    dc.register(toolkit, group_name="datacircle")
    assert toolkit.get_json_schemas() == []
    toolkit.update_tool_groups(["datacircle"], True)
    assert [s["function"]["name"] for s in toolkit.get_json_schemas()] == dc.NAMES
    alone = Toolkit()
    alone.register_tool_function(dc.datacircle_best_plans)
    schema = alone.get_json_schemas()[0]["function"]
    assert schema["name"] == "datacircle_best_plans" and "datacircle.dev" in schema["description"]
    assert schema["parameters"]["required"] == ["slug"] and "limit" in schema["parameters"]["properties"]
    assert json.loads(call1(alone, "datacircle_best_plans", {"slug": "email-finder"}))["plans"] == [BRIEF]


@only1
@pytest.mark.parametrize("stream", [False, True])
def test_v1_react_agent_runs_the_tools(stand_in, stream):
    from agentscope.agent import ReActAgent
    from agentscope.formatter import OpenAIChatFormatter
    from agentscope.message import Msg
    from agentscope.model import OpenAIChatModel
    from agentscope.tool import Toolkit
    toolkit = Toolkit()
    toolkit.register_tool_function(app_add_v1)
    dc.register(toolkit)
    agent = ReActAgent(name="Friday", sys_prompt="You help people choose an API.",
                       model=OpenAIChatModel(model_name="scripted", api_key="scripted", stream=stream,
                                             client_args={"base_url": stand_in}),
                       formatter=OpenAIChatFormatter(), toolkit=toolkit)
    reply = asyncio.run(agent(Msg("user", SCRIPT, "user")))
    sent = [t["function"]["name"] for t in ASKED[-2].get("tools") or []]
    assert all(name in sent for name in dc.NAMES + ["app_add"])
    check_script_results(last_results())
    assert reply.get_text_content().startswith("DONE ")
