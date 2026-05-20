import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from github import GithubException
from mcp.shared.exceptions import McpError

from src.connectors.github_connector import GitHubConnector


@pytest.fixture
def connector():
    return GitHubConnector({"default_org": "acme"})


# ---------------------------------------------------------------------------
# get_tools
# ---------------------------------------------------------------------------


def test_get_tools_returns_four_tools(connector):
    assert len(connector.get_tools()) == 4


def test_get_tools_returns_correct_names(connector):
    names = {t.name for t in connector.get_tools()}
    assert names == {
        "github__list_repos",
        "github__get_file",
        "github__search_code",
        "github__list_open_issues",
    }


def test_get_tools_schemas_have_required_fields(connector):
    for tool in connector.get_tools():
        schema = tool.inputSchema
        assert schema["type"] == "object"
        assert "properties" in schema
        assert "required" in schema


def test_list_repos_schema_requires_org(connector):
    tool = next(t for t in connector.get_tools() if t.name == "github__list_repos")
    assert "org" in tool.inputSchema["required"]


def test_get_file_schema_requires_repo_and_path(connector):
    tool = next(t for t in connector.get_tools() if t.name == "github__get_file")
    assert "repo" in tool.inputSchema["required"]
    assert "path" in tool.inputSchema["required"]


# ---------------------------------------------------------------------------
# validate_credentials
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_validate_credentials_returns_true_on_success(
    monkeypatch, connector
):
    monkeypatch.setenv("GITHUB_TOKEN", "valid-token")
    with patch("src.connectors.github_connector.Github") as mock_gh:
        mock_gh.return_value.get_user.return_value.login = "octocat"
        result = await connector.validate_credentials()
    assert result is True


@pytest.mark.asyncio
async def test_validate_credentials_returns_false_on_github_exception(
    monkeypatch, connector
):
    monkeypatch.setenv("GITHUB_TOKEN", "bad-token")
    with patch("src.connectors.github_connector.Github") as mock_gh:
        mock_gh.return_value.get_user.side_effect = GithubException(
            401, {"message": "Bad credentials"}, None
        )
        result = await connector.validate_credentials()
    assert result is False


@pytest.mark.asyncio
async def test_validate_credentials_returns_false_on_generic_exception(
    monkeypatch, connector
):
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    with patch("src.connectors.github_connector.Github") as mock_gh:
        mock_gh.return_value.get_user.side_effect = ConnectionError("timeout")
        result = await connector.validate_credentials()
    assert result is False


# ---------------------------------------------------------------------------
# execute_tool routing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_execute_tool_routes_list_repos(monkeypatch, connector):
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    with patch.object(connector, "_list_repos", new=AsyncMock(return_value='[]')) as m:
        await connector.execute_tool("github__list_repos", {"org": "acme"})
        m.assert_awaited_once_with("acme")


@pytest.mark.asyncio
async def test_execute_tool_routes_get_file(monkeypatch, connector):
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    with patch.object(connector, "_get_file", new=AsyncMock(return_value="content")) as m:
        await connector.execute_tool(
            "github__get_file",
            {"repo": "acme/repo", "path": "README.md", "ref": "main"},
        )
        m.assert_awaited_once_with("acme/repo", "README.md", "main")


@pytest.mark.asyncio
async def test_execute_tool_routes_search_code(monkeypatch, connector):
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    with patch.object(connector, "_search_code", new=AsyncMock(return_value='[]')) as m:
        await connector.execute_tool(
            "github__search_code", {"repo": "acme/repo", "query": "TODO"}
        )
        m.assert_awaited_once_with("acme/repo", "TODO")


@pytest.mark.asyncio
async def test_execute_tool_routes_list_open_issues(monkeypatch, connector):
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    with patch.object(
        connector, "_list_open_issues", new=AsyncMock(return_value='[]')
    ) as m:
        await connector.execute_tool(
            "github__list_open_issues", {"repo": "acme/repo", "label": "bug"}
        )
        m.assert_awaited_once_with("acme/repo", "bug")


@pytest.mark.asyncio
async def test_execute_tool_raises_mcp_error_on_unknown_tool(connector):
    with pytest.raises(McpError, match="Unknown tool"):
        await connector.execute_tool("github__nonexistent", {})


@pytest.mark.asyncio
async def test_execute_tool_wraps_github_exception_as_mcp_error(
    monkeypatch, connector
):
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    with patch("src.connectors.github_connector.Github") as mock_gh:
        mock_gh.return_value.get_organization.side_effect = GithubException(
            404, {"message": "Not Found"}, None
        )
        with pytest.raises(McpError, match="Not Found"):
            await connector.execute_tool("github__list_repos", {"org": "missing"})


# ---------------------------------------------------------------------------
# list_repos result shape
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_repos_returns_expected_fields(monkeypatch, connector):
    monkeypatch.setenv("GITHUB_TOKEN", "token")

    fake_repo = MagicMock()
    fake_repo.name = "my-repo"
    fake_repo.description = "A repo"
    fake_repo.html_url = "https://github.com/acme/my-repo"
    fake_repo.default_branch = "main"
    fake_repo.private = False

    fake_org = MagicMock()
    fake_org.get_repos.return_value = [fake_repo]

    with patch("src.connectors.github_connector.Github") as mock_gh:
        mock_gh.return_value.get_organization.return_value = fake_org
        result = await connector.execute_tool("github__list_repos", {"org": "acme"})

    data = json.loads(result)
    assert len(data) == 1
    assert data[0]["name"] == "my-repo"
    assert data[0]["visibility"] == "public"
    assert data[0]["url"] == "https://github.com/acme/my-repo"


# ---------------------------------------------------------------------------
# list_open_issues filters out PRs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_open_issues_excludes_pull_requests(monkeypatch, connector):
    monkeypatch.setenv("GITHUB_TOKEN", "token")

    from datetime import datetime

    fake_issue = MagicMock()
    fake_issue.number = 1
    fake_issue.title = "Real issue"
    fake_issue.html_url = "https://github.com/acme/repo/issues/1"
    fake_issue.labels = []
    fake_issue.created_at = datetime(2024, 1, 1)
    fake_issue.pull_request = None

    fake_pr = MagicMock()
    fake_pr.pull_request = MagicMock()

    fake_repo = MagicMock()
    fake_repo.get_issues.return_value = [fake_issue, fake_pr]

    with patch("src.connectors.github_connector.Github") as mock_gh:
        mock_gh.return_value.get_repo.return_value = fake_repo
        result = await connector.execute_tool(
            "github__list_open_issues", {"repo": "acme/repo"}
        )

    data = json.loads(result)
    assert len(data) == 1
    assert data[0]["number"] == 1
