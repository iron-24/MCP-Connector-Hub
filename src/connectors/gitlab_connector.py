import asyncio
import json
import logging
import os

import gitlab
from mcp.shared.exceptions import McpError
from mcp.types import Tool

from src.connector_base import ConnectorBase

logger = logging.getLogger(__name__)


class GitLabConnector(ConnectorBase):
    name = "gitlab"
    description = "GitLab connector — projects, files, pipelines, code search"
    required_env_vars = ["GITLAB_URL", "GITLAB_TOKEN"]

    def __init__(self, config: dict):
        super().__init__(config)
        self._client: gitlab.Gitlab | None = None

    @property
    def client(self) -> gitlab.Gitlab:
        if self._client is None:
            url = os.environ.get("GITLAB_URL") or self.config.get("url", "")
            token = os.environ["GITLAB_TOKEN"]
            self._client = gitlab.Gitlab(url=url, private_token=token)
        return self._client

    async def validate_credentials(self) -> bool:
        try:
            await asyncio.to_thread(self.client.auth)
            username = self.client.user.username if self.client.user else "unknown"
            logger.info(f"GitLab authenticated as: {username}")
            return True
        except gitlab.exceptions.GitlabAuthenticationError as e:
            logger.warning(f"GitLab credential validation failed: {e}")
            return False
        except Exception as e:
            logger.warning(f"GitLab credential validation error: {e}")
            return False

    def get_tools(self) -> list[Tool]:
        return [
            Tool(
                name="gitlab__list_projects",
                description="List GitLab projects, optionally filtered by group",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "group": {
                            "type": "string",
                            "description": "GitLab group path to filter projects (optional)",
                        }
                    },
                    "required": [],
                },
            ),
            Tool(
                name="gitlab__get_file",
                description="Get the content of a file from a GitLab project",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "project_id": {
                            "type": "integer",
                            "description": "GitLab project ID",
                        },
                        "path": {
                            "type": "string",
                            "description": "Path to the file within the project",
                        },
                        "branch": {
                            "type": "string",
                            "description": "Branch name (default: main)",
                            "default": "main",
                        },
                    },
                    "required": ["project_id", "path"],
                },
            ),
            Tool(
                name="gitlab__list_pipelines",
                description="List pipelines for a GitLab project",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "project_id": {
                            "type": "integer",
                            "description": "GitLab project ID",
                        },
                        "status": {
                            "type": "string",
                            "description": "Filter by pipeline status (e.g. running, success, failed)",
                        },
                    },
                    "required": ["project_id"],
                },
            ),
            Tool(
                name="gitlab__get_pipeline_jobs",
                description="Get jobs for a specific GitLab pipeline",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "pipeline_id": {
                            "type": "integer",
                            "description": "GitLab pipeline ID",
                        },
                        "project_id": {
                            "type": "integer",
                            "description": "GitLab project ID",
                        },
                    },
                    "required": ["pipeline_id", "project_id"],
                },
            ),
            Tool(
                name="gitlab__search_code",
                description="Search code blobs within a GitLab project",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "project_id": {
                            "type": "integer",
                            "description": "GitLab project ID",
                        },
                        "query": {
                            "type": "string",
                            "description": "Search query string",
                        },
                    },
                    "required": ["project_id", "query"],
                },
            ),
        ]

    async def execute_tool(self, tool_name: str, args: dict) -> str:
        try:
            if tool_name == "gitlab__list_projects":
                return await self._list_projects(args.get("group"))
            elif tool_name == "gitlab__get_file":
                return await self._get_file(
                    args["project_id"], args["path"], args.get("branch", "main")
                )
            elif tool_name == "gitlab__list_pipelines":
                return await self._list_pipelines(
                    args["project_id"], args.get("status")
                )
            elif tool_name == "gitlab__get_pipeline_jobs":
                return await self._get_pipeline_jobs(
                    args["pipeline_id"], args["project_id"]
                )
            elif tool_name == "gitlab__search_code":
                return await self._search_code(args["project_id"], args["query"])
            else:
                raise McpError(f"[{tool_name}] Unknown tool")
        except McpError:
            raise
        except gitlab.exceptions.GitlabError as e:
            raise McpError(f"[{tool_name}] GitLab API error: {e}")
        except Exception as e:
            raise McpError(f"[{tool_name}] Unexpected error: {e}")

    async def _list_projects(self, group: str | None) -> str:
        def _fetch():
            if group:
                g = self.client.groups.get(group)
                projects = g.projects.list(all=True)
            else:
                projects = self.client.projects.list(all=True, membership=True)
            return [
                {
                    "id": p.id,
                    "name": p.name,
                    "url": p.web_url,
                    "default_branch": getattr(p, "default_branch", "main"),
                    "last_activity": getattr(p, "last_activity_at", ""),
                }
                for p in projects
            ]

        return json.dumps(await asyncio.to_thread(_fetch), indent=2)

    async def _get_file(
        self, project_id: int, path: str, branch: str = "main"
    ) -> str:
        def _fetch():
            project = self.client.projects.get(project_id)
            f = project.files.get(file_path=path, ref=branch)
            return f.decode().decode("utf-8")

        return await asyncio.to_thread(_fetch)

    async def _list_pipelines(
        self, project_id: int, status: str | None
    ) -> str:
        def _fetch():
            project = self.client.projects.get(project_id)
            kwargs = {}
            if status:
                kwargs["status"] = status
            pipelines = project.pipelines.list(all=True, **kwargs)
            return [
                {
                    "id": p.id,
                    "status": p.status,
                    "ref": p.ref,
                    "created_at": p.created_at,
                    "duration": getattr(p, "duration", None),
                }
                for p in pipelines
            ]

        return json.dumps(await asyncio.to_thread(_fetch), indent=2)

    async def _get_pipeline_jobs(self, pipeline_id: int, project_id: int) -> str:
        def _fetch():
            project = self.client.projects.get(project_id)
            pipeline = project.pipelines.get(pipeline_id)
            jobs = pipeline.jobs.list(all=True)
            return [
                {
                    "id": j.id,
                    "name": j.name,
                    "status": j.status,
                    "stage": j.stage,
                    "duration": getattr(j, "duration", None),
                    "log_url": j.web_url,
                }
                for j in jobs
            ]

        return json.dumps(await asyncio.to_thread(_fetch), indent=2)

    async def _search_code(self, project_id: int, query: str) -> str:
        def _fetch():
            project = self.client.projects.get(project_id)
            results = project.search("blobs", query)
            return [
                {
                    "path": r.get("filename", r.get("path", "")),
                    "startline": r.get("startline", 0),
                    "data": r.get("data", ""),
                }
                for r in results
            ]

        return json.dumps(await asyncio.to_thread(_fetch), indent=2)

    async def teardown(self):
        if self._client:
            self._client = None
