import asyncio
import json
from typing import Any, Literal, Optional

from fastmcp import Client
from langchain_core.tools import StructuredTool
from pydantic import ConfigDict, Field, create_model


def _python_type(schema: dict[str, Any]):
    """Convert basic JSON Schema types into Python types."""
    # Keep enum values so the LLM sees the allowed options.
    if schema.get("enum"):
        return Literal[tuple(schema["enum"])]

    schema_type = schema.get("type", "string")

    if schema_type == "integer":
        return int
    if schema_type == "number":
        return float
    if schema_type == "boolean":
        return bool
    if schema_type == "array":
        return list[Any]
    if schema_type == "object":
        return dict[str, Any]

    return str


def _build_args_model(name: str, schema: dict[str, Any]):
    properties = schema.get("properties", {})
    required = set(schema.get("required", []))

    fields = {}
    for field_name, field_schema in properties.items():
        field_type = _python_type(field_schema)
        description = field_schema.get("description", "")

        if field_name in required:
            fields[field_name] = (field_type, Field(..., description=description))
        else:
            fields[field_name] = (
                Optional[field_type],
                Field(default=None, description=description),
            )

    return create_model(
        f"{name.title().replace('_', '')}Arguments",
        __config__=ConfigDict(extra="forbid"),
        **fields,
    )


class MCPToolRegistry:
    """Discover MCP tools and expose them as LangChain tools.

    Keeps ONE long-lived client session per server instead of opening a
    new connection (and a new stdio process) for every tool call.
    """

    def __init__(self, server_configs: dict[str, dict[str, Any]]):
        self.server_configs = server_configs
        self._tools: list[StructuredTool] | None = None
        self._clients: dict[str, Client] = {}
        self._discovery_lock = asyncio.Lock()
        self._client_lock = asyncio.Lock()

    # ---------- connection management ----------

    async def _get_client(self, server_name: str) -> Client:
        client = self._clients.get(server_name)
        if client is not None and client.is_connected():
            return client

        async with self._client_lock:
            client = self._clients.get(server_name)
            if client is not None and client.is_connected():
                return client

            client = Client(
                {"mcpServers": {server_name: self.server_configs[server_name]}}
            )
            await client.__aenter__()
            # Populates MCP parameter-header mappings once per connection.
            await client.list_tools()
            self._clients[server_name] = client
            return client

    async def _call(self, server_name: str, tool_name: str, arguments: dict):
        try:
            client = await self._get_client(server_name)
            return await client.call_tool(
                tool_name, arguments, raise_on_error=False
            )
        except Exception:
            # The session may have died: reconnect once and retry.
            self._clients.pop(server_name, None)
            client = await self._get_client(server_name)
            return await client.call_tool(
                tool_name, arguments, raise_on_error=False
            )

    async def close(self):
        for client in self._clients.values():
            try:
                await client.__aexit__(None, None, None)
            except Exception:
                pass
        self._clients.clear()
        self._tools = None

    # ---------- tool discovery ----------

    async def get_tools(self) -> list[StructuredTool]:
        if self._tools is not None:
            return self._tools

        async with self._discovery_lock:
            if self._tools is not None:
                return self._tools

            discovered_tools = []

            for server_name in self.server_configs:
                client = await self._get_client(server_name)
                mcp_tools = await client.list_tools()

                for mcp_tool in mcp_tools:
                    tool_name = f"{server_name}__{mcp_tool.name}"
                    args_schema = _build_args_model(
                        tool_name, mcp_tool.input_schema
                    )

                    async def execute(
                        _server_name=server_name,
                        _tool_name=mcp_tool.name,
                        **arguments,
                    ):
                        clean_arguments = {
                            k: v for k, v in arguments.items() if v is not None
                        }
                        result = await self._call(
                            _server_name, _tool_name, clean_arguments
                        )

                        if result.is_error:
                            raise RuntimeError(
                                f"MCP tool {_tool_name} failed: {result.content}"
                            )

                        if result.structured_content is not None:
                            return json.dumps(result.structured_content)

                        return "\n".join(
                            block.text
                            for block in result.content
                            if hasattr(block, "text")
                        )

                    discovered_tools.append(
                        StructuredTool(
                            name=tool_name,
                            description=(
                                f"[{server_name}] "
                                f"{mcp_tool.description or mcp_tool.name}"
                            ),
                            args_schema=args_schema,
                            coroutine=execute,
                        )
                    )

            self._tools = discovered_tools
            return self._tools