import json
import logging
import os

import httpx
from mcp.shared.exceptions import McpError
from mcp.types import Tool

from src.connector_base import ConnectorBase

logger = logging.getLogger(__name__)

_MAX_LOG_LINES = 200


class JenkinsConnector(ConnectorBase):
    name = "jenkins"
    description = "Jenkins connector — jobs, build status, logs, triggers"
    required_env_vars = ["JENKINS_URL", "JENKINS_USER", "JENKINS_TOKEN"]

    def __init__(self, config: dict):
        super().__init__(config)
        self._client: httpx.AsyncClient | None = None

    @property
    def base_url(self) -> str:
        url = os.environ.get("JENKINS_URL") or self.config.get("url", "")
        return url.rstrip("/")

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                auth=httpx.BasicAuth(
                    username=os.environ["JENKINS_USER"],
                    password=os.environ["JENKINS_TOKEN"],
                ),
                timeout=30.0,
            )
        return self._client

    async def validate_credentials(self) -> bool:
        try:
            response = await self.client.get(
                f"{self.base_url}/api/json?tree=mode"
            )
            response.raise_for_status()
            return True
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                logger.warning(f"Jenkins auth failed: {e.response.status_code}")
                return False
            logger.warning(f"Jenkins responded with unexpected status: {e}")
            return False
        except Exception as e:
            logger.warning(f"Jenkins connection failed: {e}")
            return False

    def get_tools(self) -> list[Tool]:
        return [
            Tool(
                name="jenkins__list_jobs",
                description="List jobs in Jenkins, optionally within a folder",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "folder": {
                            "type": "string",
                            "description": "Jenkins folder name to list jobs from (optional)",
                        }
                    },
                    "required": [],
                },
            ),
            Tool(
                name="jenkins__get_job_status",
                description="Get the status of the last build for a Jenkins job",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "job_name": {
                            "type": "string",
                            "description": "Jenkins job name (use folder/job for nested jobs)",
                        }
                    },
                    "required": ["job_name"],
                },
            ),
            Tool(
                name="jenkins__get_build_log",
                description="Get the console output for a Jenkins build (last 200 lines)",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "job_name": {
                            "type": "string",
                            "description": "Jenkins job name",
                        },
                        "build_number": {
                            "type": "integer",
                            "description": "Build number to retrieve logs for",
                        },
                    },
                    "required": ["job_name", "build_number"],
                },
            ),
            Tool(
                name="jenkins__trigger_build",
                description="Trigger a new build for a Jenkins job",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "job_name": {
                            "type": "string",
                            "description": "Jenkins job name",
                        },
                        "params": {
                            "type": "object",
                            "description": "Build parameters as key-value pairs (optional)",
                        },
                    },
                    "required": ["job_name"],
                },
            ),
        ]

    async def execute_tool(self, tool_name: str, args: dict) -> str:
        try:
            if tool_name == "jenkins__list_jobs":
                return await self._list_jobs(args.get("folder"))
            elif tool_name == "jenkins__get_job_status":
                return await self._get_job_status(args["job_name"])
            elif tool_name == "jenkins__get_build_log":
                return await self._get_build_log(
                    args["job_name"], args["build_number"]
                )
            elif tool_name == "jenkins__trigger_build":
                return await self._trigger_build(
                    args["job_name"], args.get("params")
                )
            else:
                raise McpError(f"[{tool_name}] Unknown tool")
        except McpError:
            raise
        except httpx.HTTPStatusError as e:
            raise McpError(
                f"[{tool_name}] Jenkins HTTP error {e.response.status_code}: "
                f"{e.response.text[:200]}"
            )
        except Exception as e:
            raise McpError(f"[{tool_name}] Unexpected error: {e}")

    def _job_path(self, job_name: str) -> str:
        """Convert job name (folder/job) to Jenkins URL path segment."""
        parts = job_name.split("/")
        return "/".join(f"job/{p}" for p in parts)

    async def _list_jobs(self, folder: str | None) -> str:
        base = self.base_url
        if folder:
            base = f"{base}/{self._job_path(folder)}"

        response = await self.client.get(
            f"{base}/api/json",
            params={"tree": "jobs[name,url,color,lastBuild[number]]"},
        )
        response.raise_for_status()
        data = response.json()

        jobs = [
            {
                "name": j.get("name", ""),
                "url": j.get("url", ""),
                "color": j.get("color", ""),
                "last_build_number": (j.get("lastBuild") or {}).get("number"),
            }
            for j in data.get("jobs", [])
        ]
        return json.dumps(jobs, indent=2)

    async def _get_job_status(self, job_name: str) -> str:
        url = f"{self.base_url}/{self._job_path(job_name)}/lastBuild/api/json"
        response = await self.client.get(url)
        response.raise_for_status()
        data = response.json()

        return json.dumps(
            {
                "result": data.get("result"),
                "duration": data.get("duration"),
                "timestamp": data.get("timestamp"),
                "build_number": data.get("number"),
                "url": data.get("url"),
            },
            indent=2,
        )

    async def _get_build_log(self, job_name: str, build_number: int) -> str:
        url = (
            f"{self.base_url}/{self._job_path(job_name)}"
            f"/{build_number}/consoleText"
        )
        response = await self.client.get(url)
        response.raise_for_status()
        lines = response.text.splitlines()
        if len(lines) > _MAX_LOG_LINES:
            lines = lines[-_MAX_LOG_LINES:]
        return "\n".join(lines)

    async def _trigger_build(
        self, job_name: str, params: dict | None
    ) -> str:
        job_path = self._job_path(job_name)
        if params:
            url = f"{self.base_url}/{job_path}/buildWithParameters"
            response = await self.client.post(url, params=params)
        else:
            url = f"{self.base_url}/{job_path}/build"
            response = await self.client.post(url)

        if response.status_code not in (200, 201):
            raise McpError(
                f"[jenkins__trigger_build] Unexpected status {response.status_code}"
            )

        queue_item_url = response.headers.get("Location", "")
        return json.dumps(
            {"queued": True, "queue_item_url": queue_item_url}, indent=2
        )

    async def teardown(self):
        if self._client:
            await self._client.aclose()
            self._client = None
