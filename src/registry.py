import logging
import os

from mcp.types import Tool

from src.connector_base import ConnectorBase
from src.connectors.github_connector import GitHubConnector
from src.connectors.gitlab_connector import GitLabConnector
from src.connectors.jenkins_connector import JenkinsConnector

logger = logging.getLogger(__name__)

CONNECTOR_CLASSES: dict[str, type[ConnectorBase]] = {
    "github": GitHubConnector,
    "gitlab": GitLabConnector,
    "jenkins": JenkinsConnector,
}


class Registry:
    def __init__(self, config: dict):
        self._config = config
        self._connectors: list[ConnectorBase] = []
        self._tool_map: dict[str, ConnectorBase] = {}

    async def initialize(self) -> None:
        connectors_config = self._config.get("connectors", {})

        for name, cls in CONNECTOR_CLASSES.items():
            connector_config = connectors_config.get(name, {})

            if not connector_config.get("enabled", False):
                continue

            for var in cls.required_env_vars:
                if not os.environ.get(var):
                    raise ValueError(
                        f"Missing required environment variable '{var}' for connector "
                        f"'{name}'. Set it in your .env file or environment."
                    )

            connector = cls(connector_config)

            try:
                valid = await connector.validate_credentials()
            except Exception as e:
                logger.warning(
                    f"WARNING: [{name}] credential validation raised an exception: "
                    f"{e}, skipping"
                )
                continue

            if not valid:
                logger.warning(
                    f"WARNING: [{name}] credentials invalid, skipping"
                )
                continue

            self._connectors.append(connector)
            for tool in connector.get_tools():
                self._tool_map[tool.name] = connector

            logger.info(
                f"Connector '{name}' initialized with {len(connector.get_tools())} tools"
            )

    def get_all_tools(self) -> list[Tool]:
        tools: list[Tool] = []
        for connector in self._connectors:
            tools.extend(connector.get_tools())
        return tools

    def get_connector_for_tool(self, tool_name: str) -> ConnectorBase:
        connector = self._tool_map.get(tool_name)
        if connector is None:
            raise KeyError(f"No connector registered for tool '{tool_name}'")
        return connector

    async def teardown(self) -> None:
        for connector in self._connectors:
            try:
                await connector.teardown()
            except Exception as e:
                logger.warning(
                    f"Error during teardown of connector '{connector.name}': {e}"
                )
