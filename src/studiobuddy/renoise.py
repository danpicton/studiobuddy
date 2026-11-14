"""MCP resources and reviewed, argument-validated read-only ReMCP tools."""

import asyncio
from datetime import timedelta
from typing import ClassVar
from urllib.parse import urlsplit

import httpx

from .renoise_catalogue import READ_CONTRACTS, validate_read


class ContextError(Exception):
    pass


class Renoise:
    READS: ClassVar[dict[str, str]] = {
        name: contract[0] for name, contract in READ_CONTRACTS.items()
    }

    def __init__(self, url="http://127.0.0.1:8000/mcp"):
        parsed = urlsplit(url)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in ("127.0.0.1", "::1", "localhost")
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ContextError(
                "Use a local HTTP MCP endpoint without credentials or query parameters."
            )
        self.url = url

    @classmethod
    def validate_observation(cls, uri):
        if not isinstance(uri, str) or not 1 <= len(uri) <= 512 or any(ord(c) < 32 for c in uri):
            raise ContextError("Invalid read-only observation identifier.")
        if uri.startswith("remcp:") and uri.removeprefix("remcp:") not in cls.READS:
            raise ContextError("Only approved read-only observations may be read.")

    async def resources(self, session):
        result = await session.list_resources()
        return [(str(r.uri), r.name) for r in result.resources[:100]]

    async def tool_resources(self, session):
        advertised = set()
        cursor = None
        cursors = set()
        for _ in range(8):
            result = (
                await session.list_tools(cursor=cursor) if cursor else await session.list_tools()
            )
            advertised.update(tool.name for tool in result.tools)
            cursor = getattr(result, "nextCursor", None)
            if cursor is None:
                break
            if not isinstance(cursor, str) or not cursor or cursor in cursors or len(cursor) > 2048:
                raise ContextError("Renoise tool catalogue pagination is invalid.")
            cursors.add(cursor)
        else:
            raise ContextError("Renoise tool catalogue pagination limit reached.")
        return [
            (f"remcp:{name}", label) for name, label in self.READS.items() if name in advertised
        ]

    @classmethod
    def validate_read(cls, uri, arguments):
        cls.validate_observation(uri)
        try:
            return validate_read(uri.removeprefix("remcp:"), arguments)
        except ValueError:
            raise ContextError(
                "Only approved read-only tools with valid arguments may be read."
            ) from None

    async def read_tool(self, session, uri, arguments=None):
        arguments = self.validate_read(uri, {} if arguments is None else arguments)
        if uri not in {u for u, _ in await self.tool_resources(session)}:
            raise ContextError("Only approved read-only observations may be read.")
        result = await session.call_tool(uri.removeprefix("remcp:"), arguments=arguments)
        if result.isError:
            raise ContextError("Renoise could not read this observation.")
        return "\n".join(c.text for c in result.content if c.type == "text")[:8000]

    async def observe(self, session, capabilities, uri=None, arguments=None):
        if uri:
            self.validate_observation(uri)
            if uri.startswith("remcp:"):
                if capabilities.tools is None:
                    raise ContextError("Renoise does not advertise read-only tools.")
                return await self.read_tool(session, uri, arguments)
        if uri and capabilities.resources is not None:
            return await self.read(session, uri)
        if not uri:
            entries = []
            if capabilities.tools is not None:
                entries.extend(await self.tool_resources(session))
            if capabilities.resources is not None:
                entries.extend(await self.resources(session))
            if capabilities.resources is not None or capabilities.tools is not None:
                return entries
        raise ContextError("Renoise advertises no supported read-only context interface.")

    async def read(self, session, uri):
        if uri not in {u for u, _ in await self.resources(session)}:
            raise ContextError("Only advertised resources may be read.")
        result = await session.read_resource(uri)
        return "\n".join(c.text for c in result.contents if hasattr(c, "text"))[:8000]

    async def fetch(self, uri=None, arguments=None):
        if uri is not None:
            self.validate_observation(uri)
        if uri and uri.startswith("remcp:"):
            self.validate_read(uri, {} if arguments is None else arguments)
        elif arguments is not None:
            raise ContextError("Arguments are only supported for approved ReMCP reads.")
        try:
            from mcp import ClientSession
            from mcp.client.streamable_http import streamable_http_client
        except ImportError:
            raise ContextError(
                "Install Renoise support with uv tool install --reinstall '.[renoise]'"
                " from the checkout (development: uv sync --extra renoise)."
            ) from None
        try:
            async with asyncio.timeout(8):
                async with (
                    httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False) as client,
                    streamable_http_client(self.url, http_client=client) as (
                        read,
                        write,
                        _,
                    ),
                    ClientSession(
                        read, write, read_timeout_seconds=timedelta(seconds=5)
                    ) as session,
                ):
                    initialized = await session.initialize()
                    return await self.observe(session, initialized.capabilities, uri, arguments)
        except ContextError:
            raise
        except Exception:  # noqa: BLE001 - sanitize errors at external service boundary
            raise ContextError(
                "Renoise MCP unavailable or context access unsupported. Chat still works."
            ) from None
