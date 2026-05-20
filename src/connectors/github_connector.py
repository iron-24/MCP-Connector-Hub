import asyncio
import json
import logging
import os

from github import Github, GithubException
from mcp.shared.exceptions import McpError
from mcp.types import Tool

from src.connector_base import ConnectorBase

logger = logging.getLogger(__name__)


class GitHubConnector(ConnectorBase):
    name = "github"
    description = "GitHub connector — repos, files, code search, issues"
    required_env_vars = ["GITHUB_TOKEN"]

    def __init__(self, config: dict):
        super().__init__(config)
        self._client: Github | None = None

    @property
    def client(self) -> Github:
        if self._client is None:
            self._client = Github(os.environ["GITHUB_TOKEN"])
        return self._client

    async def validate_credentials(self) -> bool:
        try:
            login = await asyncio.to_thread(lambda: self.client.get_user().login)
            logger.info(f"GitHub authenticated as: {login}")
            return True
        except GithubException as e:
            logger.warning(f"GitHub credential validation failed: {e}")
            return False
        except Exception as e:
            logger.warning(f"GitHub credential validation error: {e}")
            return False

    def get_tools(self) -> list[Tool]:
        return [
            Tool(
                name="github__list_repos",
                description="List repositories for a GitHub organization",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "org": {
                            "type": "string",
                            "description": "GitHub organization name",
                        }
                    },
                    "required": ["org"],
                },
            ),
            Tool(
                name="github__get_file",
                description="Get the content of a file from a GitHub repository",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "repo": {
                            "type": "string",
                            "description": "Repository in 'owner/repo' format",
                        },
                        "path": {
                            "type": "string",
                            "description": "Path to the file within the repository",
                        },
                        "ref": {
                            "type": "string",
                            "description": "Branch, tag, or commit SHA (default: main)",
                            "default": "main",
                        },
                    },
                    "required": ["repo", "path"],
                },
            ),
            Tool(
                name="github__search_code",
                description="Search code within a GitHub repository",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "repo": {
                            "type": "string",
                            "description": "Repository in 'owner/repo' format",
                        },
                        "query": {
                            "type": "string",
                            "description": "Search query string",
                        },
                    },
                    "required": ["repo", "query"],
                },
            ),
            Tool(
                name="github__list_open_issues",
                description="List open issues for a GitHub repository",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "repo": {
                            "type": "string",
                            "description": "Repository in 'owner/repo' format",
                        },
                        "label": {
                            "type": "string",
                            "description": "Filter issues by label (optional)",
                        },
                    },
                    "required": ["repo"],
                },
            ),
        ]

    async def execute_tool(self, tool_name: str, args: dict) -> str:
        try:
            if tool_name == "github__list_repos":
                return await self._list_repos(args["org"])
            elif tool_name == "github__get_file":
                return await self._get_file(
                    args["repo"], args["path"], args.get("ref", "main")
                )
            elif tool_name == "github__search_code":
                return await self._search_code(args["repo"], args["query"])
            elif tool_name == "github__list_open_issues":
                return await self._list_open_issues(args["repo"], args.get("label"))
            else:
                raise McpError(f"[{tool_name}] Unknown tool")
        except McpError:
            raise
        except GithubException as e:
            msg = e.data.get("message", str(e)) if isinstance(e.data, dict) else str(e)
            raise McpError(f"[{tool_name}] GitHub API error: {msg}")
        except Exception as e:
            raise McpError(f"[{tool_name}] Unexpected error: {e}")

    async def _list_repos(self, org: str) -> str:
        def _fetch():
            organization = self.client.get_organization(org)
            return [
                {
                    "name": r.name,
                    "description": r.description or "",
                    "url": r.html_url,
                    "default_branch": r.default_branch,
                    "visibility": "private" if r.private else "public",
                }
                for r in organization.get_repos()
            ]

        return json.dumps(await asyncio.to_thread(_fetch), indent=2)

    async def _get_file(self, repo: str, path: str, ref: str = "main") -> str:
        def _fetch():
            content = self.client.get_repo(repo).get_contents(path, ref=ref)
            if isinstance(content, list):
                raise McpError(
                    f"[github__get_file] '{path}' is a directory, not a file"
                )
            return content.decoded_content.decode("utf-8")

        return await asyncio.to_thread(_fetch)

    async def _search_code(self, repo: str, query: str) -> str:
        def _fetch():
            results = self.client.search_code(f"{query} repo:{repo}")
            items = []
            for item in results:
                snippet = ""
                try:
                    snippet = item.decoded_content.decode("utf-8")[:500]
                except Exception:
                    pass
                items.append(
                    {"path": item.path, "url": item.html_url, "snippet": snippet}
                )
            return items

        return json.dumps(await asyncio.to_thread(_fetch), indent=2)

    async def _list_open_issues(self, repo: str, label: str | None = None) -> str:
        def _fetch():
            r = self.client.get_repo(repo)
            kwargs: dict = {"state": "open"}
            if label:
                kwargs["labels"] = [label]
            return [
                {
                    "number": issue.number,
                    "title": issue.title,
                    "url": issue.html_url,
                    "labels": [lbl.name for lbl in issue.labels],
                    "created_at": issue.created_at.isoformat(),
                }
                for issue in r.get_issues(**kwargs)
                if not issue.pull_request
            ]

        return json.dumps(await asyncio.to_thread(_fetch), indent=2)

    async def teardown(self):
        if self._client:
            self._client.close()
            self._client = None
