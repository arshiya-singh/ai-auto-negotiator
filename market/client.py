"""Allowlist by construction: inventory_search, vehicle_get and decode_vin only."""

import asyncio
import json
from collections.abc import Awaitable, Callable

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError
from mcp.types import CallToolResult, TextContent

from . import Decode, Detail, Search, VehicleSpecs, normalize

ENDPOINT = "https://mcp.caredge.com/mcp"


Query = Search | Detail | Decode
Transport = Callable[[Query], Awaitable[CallToolResult]]
TRANSPORT_ERRORS = (TimeoutError, OSError, httpx.HTTPError, McpError, ExceptionGroup)


async def fetch(query: Query) -> CallToolResult:
    tool = {Search: "inventory_search", Detail: "vehicle_get", Decode: "decode_vin"}[
        type(query)
    ]
    async with (
        streamable_http_client(ENDPOINT, terminate_on_close=False) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        return await session.call_tool(tool, query.arguments())


def transient(exc: Exception) -> bool:
    if isinstance(exc, ExceptionGroup):
        return any(transient(e) for e in exc.exceptions if isinstance(e, Exception))
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (408, 500, 502, 503, 504)
    return isinstance(exc, (TimeoutError, httpx.TransportError, ConnectionError))


class ListingNotFoundError(ValueError):
    """The requested listing was not in CarEdge inventory."""


def unpack(result: CallToolResult) -> dict:
    body = result.structuredContent
    if body is None and result.content and isinstance(result.content[0], TextContent):
        body = json.loads(result.content[0].text)
    if not isinstance(body, dict):
        raise TypeError("Invalid MCP response")
    error = body.get("error")
    if isinstance(error, dict) and error.get("code") == "not_found":
        raise ListingNotFoundError
    if isinstance(error, dict) and error.get("code") == "inventory_unavailable":
        raise ConnectionError("Inventory temporarily unavailable")
    if result.isError or error:
        raise ValueError("CarEdge could not fulfill this request")
    return body


async def specs_only(query: Detail, transport: Transport) -> dict | None:
    """Try VIN identification once, never infer inventory from registration data."""
    try:
        async with asyncio.timeout(12):
            result = await transport(Decode(vin=query.vin))
        specs = VehicleSpecs.model_validate(unpack(result).get("data"))
    except TRANSPORT_ERRORS + (ValueError, TypeError):
        return None
    if specs.vin != query.vin:
        return None
    return {
        "status": "specs_only",
        "listings": [],
        "specs": specs.model_dump(exclude_none=True),
        "notice": "CarEdge has no matching listing. NHTSA decoded the VIN only. Price and availability are unverified. No market evidence saved.",
    }


async def research(
    query: Search | Detail,
    *,
    transport: Transport = fetch,
) -> dict:
    """One retry for transient errors; never substitute simulated listings."""
    notice = "CarEdge connection failed. Retry later or use local quote analysis."
    for attempt in (1, 2):
        try:
            async with asyncio.timeout(12):
                result = await transport(query)
        except TRANSPORT_ERRORS as exc:
            # MCP's transport can wrap the underlying HTTP failure in a task group.
            retry = transient(exc)
        else:
            try:
                return normalize(query, unpack(result))
            except ListingNotFoundError:
                if isinstance(query, Detail):
                    fallback = await specs_only(query, transport)
                    if fallback:
                        return fallback
                return {
                    "status": "not_found",
                    "attempts": attempt,
                    "listings": [],
                    "notice": "CarEdge found no matching listing. Check the VIN and any dealer slug, or search inventory again. This does not mean the car was sold.",
                }
            except (TypeError, ValueError):
                notice = "CarEdge returned an error or an unexpected record. No verified listing was saved."
                retry = False
            except ConnectionError:
                notice = "CarEdge inventory is temporarily unavailable. Retry later."
                retry = True
        if not retry or attempt == 2:
            break
        await asyncio.sleep(0.25)
    return {
        "status": "unavailable",
        "attempts": attempt,
        "listings": [],
        "notice": notice,
    }
