# ============================================================
# HOW TO ADD A CONNECTOR
# 1. Copy this file: cp _template.py myservice_connector.py
# 2. Rename the class and set name, description, required_env_vars
# 3. Implement the 4 methods below
# 4. Add your connector to registry.py imports (2 lines)
# 5. Add an entry to config.yaml
# Done. No changes needed anywhere else.
# ============================================================

import asyncio
import json
import logging

from mcp.shared.exceptions import McpError
from mcp.types import Tool

from src.connector_base import ConnectorBase

logger = logging.getLogger(__name__)


class TemplateConnector(ConnectorBase):
    """Template connector — replace with your service name and description."""

    name = "template"  # TODO: unique slug, e.g. "jira", "pagerduty", "datadog"
    description = "Template connector"  # TODO: one line shown at startup
    required_env_vars = ["TEMPLATE_TOKEN"]  # TODO: every env var your connector reads

    def __init__(self, config: dict):
        super().__init__(config)
        # TODO: declare any client objects here; do not connect yet
        self._client = None

    async def validate_credentials(self) -> bool:
        """
        Make a lightweight API call to verify authentication.

        Return True if auth works, False to skip this connector with a warning.
        Never raise — catch all exceptions and return False.
        """
        try:
            # TODO: replace with a real auth check, e.g. fetch current user
            # import os
            # token = os.environ["TEMPLATE_TOKEN"]
            # response = await some_client.get("/me", headers={"Authorization": f"Bearer {token}"})
            # response.raise_for_status()
            return True  # TODO: return actual result
        except Exception as e:
            logger.warning(f"[{self.name}] credential check failed: {e}")
            return False

    def get_tools(self) -> list[Tool]:
        """
        Return every MCP Tool this connector exposes.

        Tool names must follow the pattern: <connector_name>__<action>
        inputSchema is a JSON Schema object — list every parameter here.
        """
        return [
            Tool(
                name="template__example_action",  # TODO: rename
                description="Description shown to the LLM",  # TODO: fill in
                inputSchema={
                    "type": "object",
                    "properties": {
                        "param1": {
                            "type": "string",
                            "description": "What param1 means",  # TODO: your params
                        }
                    },
                    "required": ["param1"],  # TODO: which params are mandatory
                },
            ),
            # TODO: add more Tool() entries as needed
        ]

    async def execute_tool(self, tool_name: str, args: dict) -> str:
        """
        Route tool_name to a handler method and return a JSON string result.

        Raise McpError on any failure — the message is returned to the caller.
        """
        try:
            if tool_name == "template__example_action":
                return await self._example_action(args["param1"])
            else:
                raise McpError(f"[{tool_name}] Unknown tool")
        except McpError:
            raise
        except Exception as e:
            raise McpError(f"[{tool_name}] error: {e}")

    async def _example_action(self, param1: str) -> str:
        """
        Implement one action here.

        For synchronous client libraries use asyncio.to_thread(); for async
        clients (httpx, aiohttp) use await directly.
        Return a JSON string so the LLM receives structured data.
        """

        def _sync_call():
            # TODO: replace with your actual API call
            return {"result": f"processed {param1}"}

        result = await asyncio.to_thread(_sync_call)
        return json.dumps(result, indent=2)

    async def teardown(self):
        """
        Release any open connections or sessions.
        Called automatically on server shutdown — keep it idempotent.
        """
        # TODO: close your client/session here if needed
        self._client = None
