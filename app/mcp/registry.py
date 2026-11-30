import asyncio

from app.mcp.server_config import MCP_SERVER_CONFIGS
from app.mcp.tool_registry import MCPToolRegistry

mcp_registry = MCPToolRegistry(MCP_SERVER_CONFIGS)

_tools_cache = None
_tools_lock = asyncio.Lock()


async def get_mcp_tools():
    global _tools_cache
    if _tools_cache is not None:
        return _tools_cache
    async with _tools_lock:
        if _tools_cache is None:
            _tools_cache = await mcp_registry.get_tools()
    return _tools_cache