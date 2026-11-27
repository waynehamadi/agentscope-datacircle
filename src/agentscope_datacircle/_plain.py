"""The four calls of Datacircle's open API as plain functions giving dicts, and what a model reads of each tool: its
name, its description and its parameters as a JSON schema. Both AgentScope 1 and 2 tools are made from these."""

import json
import urllib.parse
from typing import Any, Dict, Optional

from agentscope_datacircle import _api

NAMES = ["datacircle_list_apis", "datacircle_best_plans", "datacircle_search_plans", "datacircle_provider"]


def _best(plans: Any) -> Optional[Dict[str, Any]]:
    """A provider's best plan on an API: its lowest rank, a plan with no score having none."""
    ranked = sorted(plans, key=lambda plan: plan.get("rank") if isinstance(plan.get("rank"), (int, float)) else float("inf"))
    return _api.brief(ranked[0], ["plan", "score", "perThousand", "page"]) if ranked else None


def _text(value: Any) -> Optional[str]:
    """A text argument as the API takes it: a number made text, null left out."""
    return None if value is None else str(value)


def list_apis(query: Optional[str] = None, limit: Optional[int] = None) -> Dict[str, Any]:
    """Every API on the sheet, those whose name or slug holds the most words of query first: {"total", "apis"}."""
    count = _api.whole("limit", limit, 1, 200) or 20
    apis = _api.get("/apis")
    words = [word for word in str(query or "").lower().replace("-", " ").split() if word]
    held = []
    for index, api in enumerate(apis):
        name = f"{api.get('api', '')} {str(api.get('slug', '')).replace('-', ' ')}".lower()
        matched = sum(word in name for word in words)
        if matched or not words:
            held.append((-matched, index, api))
    found = [_api.brief(api, _api.API_KEYS) for _, _, api in sorted(held, key=lambda h: h[:2])]
    return {"total": len(found), "apis": found[:count]}


def best_plans(slug: Optional[str] = None, limit: Optional[int] = None) -> Dict[str, Any]:
    """One API's plans best first by score, each with its rank."""
    made = _api.slug(slug)
    if not made:
        raise _api.DatacircleError("Give an API's slug, like 'email-finder'. The list of APIs gives every slug.")
    answer = _api.get(f"/apis/{urllib.parse.quote(made)}/best", {"limit": _api.whole("limit", limit, 1, 50)})
    return {**answer, "plans": [_api.brief(plan) for plan in answer.get("plans") or []]}


def search_plans(api: Optional[str] = None, query: Optional[str] = None, sort: Optional[str] = None,
                 limit: Optional[int] = None, offset: Optional[int] = None) -> Dict[str, Any]:
    """Every plan, or one API's, or those whose provider or plan name holds every word of query: {"total", "offset", "plans"}."""
    order = str(sort).strip().lower() if sort not in (None, "") else None
    if order is not None and order not in ("score", "provider", "price"):
        raise _api.DatacircleError(f"sort must be score, provider or price, not {sort!r}")
    params = {"api": _text(api), "query": _text(query), "sort": order, "limit": _api.whole("limit", limit, 1, 50),
              "offset": _api.whole("offset", offset, 0)}
    answer = _api.get("/plans", params)
    return {**answer, "plans": [_api.brief(plan) for plan in answer.get("plans") or []]}


def provider(slug: Optional[str] = None) -> Dict[str, Any]:
    """One provider's APIs, its rank on each and its best plan there. A name is made a slug."""
    made = _api.slug(slug)
    if not made:
        raise _api.DatacircleError("Give a provider's slug or name, like 'bright-data' or 'Bright Data'")
    answer = _api.get(f"/providers/{urllib.parse.quote(made)}")
    apis = [{**_api.brief(entry, ["api", "slug", "rank", "bestPage"]), "plans": len(entry.get("plans") or []),
             "best": _best(entry.get("plans") or [])} for entry in answer.get("apis") or []]
    return {**answer, "apis": apis}


def _schema(properties: Dict[str, Any], required: Optional[list] = None) -> Dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or []}


_PRICE = " perThousand is a plan's price of 1,000 items in dollars, pay the plan's whole price in its currency."
_LIMIT = {"type": "integer", "minimum": 1, "maximum": 50, "description": "How many plans to give, 1 to 50. 10 when left out."}

# Each tool: (its description, its parameters, the plain function it calls with them).
TOOLS = {
    "datacircle_list_apis": (
        "Lists the GTM APIs on Datacircle's sheet (https://datacircle.dev), with each API's slug, how many plans and "
        "providers it has and its best plan. Use it first to find an API's slug. Gives total, the APIs found, and apis, "
        "up to limit of them.",
        _schema({
            "query": {"type": "string", "description": "Words of the API's name or slug, like 'email' or 'linkedin "
                      "profile': the APIs that hold the most of them come first. The sheet's order when left out."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 200, "description": "How many APIs to give, 1 to "
                      "200. 20 when left out."},
        }),
        lambda args: list_apis(_text(args.get("query")), args.get("limit")),
    ),
    "datacircle_best_plans": (
        "Gives an API's plans best first by their score out of 100 on Datacircle's benchmark (https://datacircle.dev), "
        "each with its rank, provider, plan, $ per 1,000 calls and its page: the best providers of an API." + _PRICE,
        _schema({
            "slug": {"type": "string", "description": "The API's slug, like 'email-finder' or 'linkedin-profile'. The "
                     "list of APIs gives every slug."},
            "limit": _LIMIT,
        }, ["slug"]),
        lambda args: best_plans(_text(args.get("slug")), args.get("limit")),
    ),
    "datacircle_search_plans": (
        "Searches every plan on Datacircle's sheet (https://datacircle.dev), or one API's, by provider or plan name, "
        "sorted by score, provider or price. Gives total, offset and up to limit plans." + _PRICE,
        _schema({
            "api": {"type": "string", "description": "Only this API's plans: its name or slug, like 'email-finder'. A "
                    "provider's name goes in query, never here. Every API when left out."},
            "query": {"type": "string", "description": "Words that must all appear in the provider's or plan's name, "
                      "like 'bright data'."},
            "sort": {"type": "string", "enum": ["score", "provider", "price"], "description": "score (best first, the "
                     "default), provider (A to Z) or price ($ per 1,000, lowest first)."},
            "limit": _LIMIT,
            "offset": {"type": "integer", "minimum": 0, "description": "How many found plans to skip first. 0 when "
                       "left out."},
        }),
        lambda args: search_plans(args.get("api"), args.get("query"), args.get("sort"), args.get("limit"),
                                  args.get("offset")),
    ),
    "datacircle_provider": (
        "Gives each API one provider sells and its rank on each on Datacircle's benchmark (https://datacircle.dev), "
        "with its best plan there.",
        _schema({
            "slug": {"type": "string", "description": "The provider's slug, like 'bright-data', or its name, like "
                     "'Bright Data': the name is made a slug."},
        }, ["slug"]),
        lambda args: provider(_text(args.get("slug"))),
    ),
}


def answer(name: str, args: Dict[str, Any]) -> "tuple[str, bool]":
    """A tool's call with the model's arguments: the answer as JSON text and True, or {"error": ...} and False when the
    API or the tool refused it, in their words, so the model can call again."""
    try:
        return json.dumps(TOOLS[name][2](args), ensure_ascii=False), True
    except _api.DatacircleError as error:
        return json.dumps({"error": str(error)}, ensure_ascii=False), False
