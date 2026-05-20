from abc import ABC, abstractmethod

from mcp.types import Tool


class ConnectorBase(ABC):
    name: str
    description: str
    required_env_vars: list[str]

    def __init__(self, config: dict):
        self.config = config

    @abstractmethod
    async def validate_credentials(self) -> bool:
        """Ping the API to confirm auth works. Returns False to skip with a warning."""

    @abstractmethod
    def get_tools(self) -> list[Tool]:
        """Return all MCP Tool objects this connector exposes."""

    @abstractmethod
    async def execute_tool(self, tool_name: str, args: dict) -> str:
        """Dispatch to the correct handler. Raise McpError on failure."""

    async def teardown(self):
        """Close sessions, connections. Called on server shutdown."""
