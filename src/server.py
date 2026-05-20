import asyncio
import logging

import mcp.types as types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from src.config import get_config
from src.registry import Registry

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

app = Server("mcp-connector-hub")
registry: Registry | None = None


@app.list_tools()
async def list_tools() -> list[types.Tool]:
    assert registry is not None
    return registry.get_all_tools()


@app.call_tool()
async def call_tool(
    name: str, arguments: dict | None
) -> list[types.TextContent]:
    assert registry is not None
    connector = registry.get_connector_for_tool(name)
    result = await connector.execute_tool(name, arguments or {})
    return [types.TextContent(type="text", text=result)]


async def main() -> None:
    global registry

    config = get_config()
    registry = Registry(config)
    await registry.initialize()

    tools = registry.get_all_tools()
    active_names = sorted(c.name for c in registry._connectors)

    logger.info(
        f"Active connectors: {', '.join(active_names) if active_names else 'none'}"
    )
    logger.info(f"Total tools registered: {len(tools)}")

    try:
        async with stdio_server() as (read_stream, write_stream):
            await app.run(
                read_stream,
                write_stream,
                app.create_initialization_options(),
            )
    finally:
        await registry.teardown()
        logger.info("Server shut down cleanly.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Interrupted.")
