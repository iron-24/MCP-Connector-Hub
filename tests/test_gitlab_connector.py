import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

import gitlab
from mcp.shared.exceptions import McpError

from src.connectors.gitlab_connector import GitLabConnector


@pytest.fixture
def connector():
    return GitLabConnector({"url": "https://gitlab.example.com"})


# ---------------------------------------------------------------------------
# get_tools
# ---------------------------------------------------------------------------


def test_get_tools_returns_five_tools(connector):
    assert len(connector.get_tools()) == 5


def test_get_tools_returns_correct_names(connector):
    names = {t.name for t in connector.get_tools()}
    assert names == {
        "gitlab__list_projects",
        "gitlab__get_file",
        "gitlab__list_pipelines",
        "gitlab__get_pipeline_jobs",
        "gitlab__search_code",
    }


def test_get_tools_schemas_are_objects(connector):
    for tool in connector.get_tools():
        assert tool.inputSchema["type"] == "object"
        assert "properties" in tool.inputSchema


def test_get_pipeline_jobs_schema_requires_both_ids(connector):
    tool = next(
        t for t in connector.get_tools() if t.name == "gitlab__get_pipeline_jobs"
    )
    assert "pipeline_id" in tool.inputSchema["required"]
    assert "project_id" in tool.inputSchema["required"]


# ---------------------------------------------------------------------------
# validate_credentials
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_validate_credentials_returns_true_on_success(
    monkeypatch, connector
):
    monkeypatch.setenv("GITLAB_URL", "https://gitlab.example.com")
    monkeypatch.setenv("GITLAB_TOKEN", "valid-token")

    with patch("src.connectors.gitlab_connector.gitlab.Gitlab") as mock_gl:
        instance = MagicMock()
        instance.auth = MagicMock(return_value=None)
        instance.user = MagicMock(username="alice")
        mock_gl.return_value = instance

        result = await connector.validate_credentials()

    assert result is True


@pytest.mark.asyncio
async def test_validate_credentials_returns_false_on_auth_error(
    monkeypatch, connector
):
    monkeypatch.setenv("GITLAB_URL", "https://gitlab.example.com")
    monkeypatch.setenv("GITLAB_TOKEN", "bad-token")

    with patch("src.connectors.gitlab_connector.gitlab.Gitlab") as mock_gl:
        instance = MagicMock()
        instance.auth.side_effect = gitlab.exceptions.GitlabAuthenticationError(
            "401 Unauthorized"
        )
        mock_gl.return_value = instance

        result = await connector.validate_credentials()

    assert result is False


@pytest.mark.asyncio
async def test_validate_credentials_returns_false_on_connection_error(
    monkeypatch, connector
):
    monkeypatch.setenv("GITLAB_URL", "https://gitlab.example.com")
    monkeypatch.setenv("GITLAB_TOKEN", "token")

    with patch("src.connectors.gitlab_connector.gitlab.Gitlab") as mock_gl:
        instance = MagicMock()
        instance.auth.side_effect = ConnectionError("unreachable")
        mock_gl.return_value = instance

        result = await connector.validate_credentials()

    assert result is False


# ---------------------------------------------------------------------------
# execute_tool routing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_execute_tool_routes_list_projects(connector):
    with patch.object(
        connector, "_list_projects", new=AsyncMock(return_value="[]")
    ) as m:
        await connector.execute_tool("gitlab__list_projects", {"group": "eng"})
        m.assert_awaited_once_with("eng")


@pytest.mark.asyncio
async def test_execute_tool_routes_get_file(connector):
    with patch.object(
        connector, "_get_file", new=AsyncMock(return_value="content")
    ) as m:
        await connector.execute_tool(
            "gitlab__get_file",
            {"project_id": 42, "path": "README.md", "branch": "main"},
        )
        m.assert_awaited_once_with(42, "README.md", "main")


@pytest.mark.asyncio
async def test_execute_tool_routes_list_pipelines(connector):
    with patch.object(
        connector, "_list_pipelines", new=AsyncMock(return_value="[]")
    ) as m:
        await connector.execute_tool(
            "gitlab__list_pipelines", {"project_id": 42, "status": "failed"}
        )
        m.assert_awaited_once_with(42, "failed")


@pytest.mark.asyncio
async def test_execute_tool_routes_get_pipeline_jobs(connector):
    with patch.object(
        connector, "_get_pipeline_jobs", new=AsyncMock(return_value="[]")
    ) as m:
        await connector.execute_tool(
            "gitlab__get_pipeline_jobs", {"pipeline_id": 7, "project_id": 42}
        )
        m.assert_awaited_once_with(7, 42)


@pytest.mark.asyncio
async def test_execute_tool_routes_search_code(connector):
    with patch.object(
        connector, "_search_code", new=AsyncMock(return_value="[]")
    ) as m:
        await connector.execute_tool(
            "gitlab__search_code", {"project_id": 42, "query": "def main"}
        )
        m.assert_awaited_once_with(42, "def main")


@pytest.mark.asyncio
async def test_execute_tool_raises_on_unknown_tool(connector):
    with pytest.raises(McpError, match="Unknown tool"):
        await connector.execute_tool("gitlab__nonexistent", {})


@pytest.mark.asyncio
async def test_execute_tool_wraps_gitlab_error_as_mcp_error(
    monkeypatch, connector
):
    monkeypatch.setenv("GITLAB_URL", "https://gitlab.example.com")
    monkeypatch.setenv("GITLAB_TOKEN", "token")

    with patch("src.connectors.gitlab_connector.gitlab.Gitlab") as mock_gl:
        instance = MagicMock()
        instance.projects.get.side_effect = gitlab.exceptions.GitlabGetError(
            "404 Not Found"
        )
        mock_gl.return_value = instance

        with pytest.raises(McpError, match="GitLab API error"):
            await connector.execute_tool(
                "gitlab__list_pipelines", {"project_id": 9999}
            )


# ---------------------------------------------------------------------------
# list_projects result shape
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_projects_returns_expected_fields(monkeypatch, connector):
    monkeypatch.setenv("GITLAB_URL", "https://gitlab.example.com")
    monkeypatch.setenv("GITLAB_TOKEN", "token")

    fake_project = MagicMock()
    fake_project.id = 1
    fake_project.name = "my-project"
    fake_project.web_url = "https://gitlab.example.com/acme/my-project"
    fake_project.default_branch = "main"
    fake_project.last_activity_at = "2024-01-01T00:00:00Z"

    with patch("src.connectors.gitlab_connector.gitlab.Gitlab") as mock_gl:
        instance = MagicMock()
        instance.projects.list.return_value = [fake_project]
        mock_gl.return_value = instance

        result = await connector.execute_tool("gitlab__list_projects", {})

    data = json.loads(result)
    assert len(data) == 1
    assert data[0]["id"] == 1
    assert data[0]["name"] == "my-project"
    assert data[0]["default_branch"] == "main"
