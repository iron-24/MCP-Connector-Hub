import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from mcp.shared.exceptions import McpError

from src.connectors.jenkins_connector import JenkinsConnector


@pytest.fixture
def connector():
    return JenkinsConnector({"url": "http://jenkins.example.com"})


def _make_response(status_code: int, body: dict | str = "", headers: dict | None = None):
    """Build a minimal fake httpx.Response."""
    if isinstance(body, dict):
        content = json.dumps(body).encode()
        text = json.dumps(body)
    else:
        content = body.encode()
        text = body

    mock_resp = MagicMock(spec=httpx.Response)
    mock_resp.status_code = status_code
    mock_resp.content = content
    mock_resp.text = text
    mock_resp.json = MagicMock(return_value=json.loads(text) if isinstance(body, dict) else {})
    mock_resp.headers = headers or {}
    mock_resp.raise_for_status = MagicMock()
    if status_code >= 400:
        mock_resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            message=f"HTTP {status_code}",
            request=MagicMock(),
            response=mock_resp,
        )
    return mock_resp


# ---------------------------------------------------------------------------
# get_tools
# ---------------------------------------------------------------------------


def test_get_tools_returns_four_tools(connector):
    assert len(connector.get_tools()) == 4


def test_get_tools_returns_correct_names(connector):
    names = {t.name for t in connector.get_tools()}
    assert names == {
        "jenkins__list_jobs",
        "jenkins__get_job_status",
        "jenkins__get_build_log",
        "jenkins__trigger_build",
    }


def test_get_tools_schemas_are_valid(connector):
    for tool in connector.get_tools():
        assert tool.inputSchema["type"] == "object"
        assert "properties" in tool.inputSchema


def test_get_build_log_schema_requires_job_and_build_number(connector):
    tool = next(
        t for t in connector.get_tools() if t.name == "jenkins__get_build_log"
    )
    assert "job_name" in tool.inputSchema["required"]
    assert "build_number" in tool.inputSchema["required"]


# ---------------------------------------------------------------------------
# validate_credentials
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_validate_credentials_returns_true_on_success(monkeypatch, connector):
    monkeypatch.setenv("JENKINS_URL", "http://jenkins.example.com")
    monkeypatch.setenv("JENKINS_USER", "admin")
    monkeypatch.setenv("JENKINS_TOKEN", "token")

    resp = _make_response(200, {"mode": "NORMAL"})

    with patch("src.connectors.jenkins_connector.httpx.AsyncClient") as mock_cls:
        instance = MagicMock()
        instance.__aenter__ = AsyncMock(return_value=instance)
        instance.__aexit__ = AsyncMock(return_value=False)
        instance.get = AsyncMock(return_value=resp)
        mock_cls.return_value = instance

        result = await connector.validate_credentials()

    assert result is True


@pytest.mark.asyncio
async def test_validate_credentials_returns_false_on_401(monkeypatch, connector):
    monkeypatch.setenv("JENKINS_URL", "http://jenkins.example.com")
    monkeypatch.setenv("JENKINS_USER", "admin")
    monkeypatch.setenv("JENKINS_TOKEN", "bad-token")

    resp = _make_response(401, "Unauthorized")

    with patch("src.connectors.jenkins_connector.httpx.AsyncClient") as mock_cls:
        instance = MagicMock()
        instance.get = AsyncMock(return_value=resp)
        mock_cls.return_value = instance

        result = await connector.validate_credentials()

    assert result is False


@pytest.mark.asyncio
async def test_validate_credentials_returns_false_on_connection_error(
    monkeypatch, connector
):
    monkeypatch.setenv("JENKINS_URL", "http://jenkins.example.com")
    monkeypatch.setenv("JENKINS_USER", "admin")
    monkeypatch.setenv("JENKINS_TOKEN", "token")

    with patch("src.connectors.jenkins_connector.httpx.AsyncClient") as mock_cls:
        instance = MagicMock()
        instance.get = AsyncMock(side_effect=httpx.ConnectError("refused"))
        mock_cls.return_value = instance

        result = await connector.validate_credentials()

    assert result is False


# ---------------------------------------------------------------------------
# execute_tool routing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_execute_tool_routes_list_jobs(connector):
    with patch.object(
        connector, "_list_jobs", new=AsyncMock(return_value="[]")
    ) as m:
        await connector.execute_tool("jenkins__list_jobs", {"folder": "builds"})
        m.assert_awaited_once_with("builds")


@pytest.mark.asyncio
async def test_execute_tool_routes_get_job_status(connector):
    with patch.object(
        connector, "_get_job_status", new=AsyncMock(return_value="{}")
    ) as m:
        await connector.execute_tool(
            "jenkins__get_job_status", {"job_name": "my-job"}
        )
        m.assert_awaited_once_with("my-job")


@pytest.mark.asyncio
async def test_execute_tool_routes_get_build_log(connector):
    with patch.object(
        connector, "_get_build_log", new=AsyncMock(return_value="log")
    ) as m:
        await connector.execute_tool(
            "jenkins__get_build_log", {"job_name": "my-job", "build_number": 5}
        )
        m.assert_awaited_once_with("my-job", 5)


@pytest.mark.asyncio
async def test_execute_tool_routes_trigger_build(connector):
    with patch.object(
        connector, "_trigger_build", new=AsyncMock(return_value="{}")
    ) as m:
        await connector.execute_tool(
            "jenkins__trigger_build",
            {"job_name": "my-job", "params": {"ENV": "prod"}},
        )
        m.assert_awaited_once_with("my-job", {"ENV": "prod"})


@pytest.mark.asyncio
async def test_execute_tool_raises_on_unknown_tool(connector):
    with pytest.raises(McpError, match="Unknown tool"):
        await connector.execute_tool("jenkins__nonexistent", {})


# ---------------------------------------------------------------------------
# list_jobs result shape
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_jobs_returns_expected_fields(monkeypatch, connector):
    monkeypatch.setenv("JENKINS_URL", "http://jenkins.example.com")
    monkeypatch.setenv("JENKINS_USER", "admin")
    monkeypatch.setenv("JENKINS_TOKEN", "token")

    body = {
        "jobs": [
            {
                "name": "deploy-prod",
                "url": "http://jenkins.example.com/job/deploy-prod/",
                "color": "blue",
                "lastBuild": {"number": 99},
            }
        ]
    }
    resp = _make_response(200, body)

    with patch("src.connectors.jenkins_connector.httpx.AsyncClient") as mock_cls:
        instance = MagicMock()
        instance.get = AsyncMock(return_value=resp)
        mock_cls.return_value = instance

        result = await connector.execute_tool("jenkins__list_jobs", {})

    data = json.loads(result)
    assert len(data) == 1
    assert data[0]["name"] == "deploy-prod"
    assert data[0]["last_build_number"] == 99
    assert data[0]["color"] == "blue"


# ---------------------------------------------------------------------------
# get_build_log truncation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_build_log_truncates_to_200_lines(monkeypatch, connector):
    monkeypatch.setenv("JENKINS_URL", "http://jenkins.example.com")
    monkeypatch.setenv("JENKINS_USER", "admin")
    monkeypatch.setenv("JENKINS_TOKEN", "token")

    big_log = "\n".join(f"line {i}" for i in range(500))
    resp = _make_response(200, big_log)

    with patch("src.connectors.jenkins_connector.httpx.AsyncClient") as mock_cls:
        instance = MagicMock()
        instance.get = AsyncMock(return_value=resp)
        mock_cls.return_value = instance

        result = await connector.execute_tool(
            "jenkins__get_build_log", {"job_name": "my-job", "build_number": 1}
        )

    lines = result.splitlines()
    assert len(lines) == 200
    assert lines[0] == "line 300"
    assert lines[-1] == "line 499"


# ---------------------------------------------------------------------------
# trigger_build
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_trigger_build_returns_queue_url(monkeypatch, connector):
    monkeypatch.setenv("JENKINS_URL", "http://jenkins.example.com")
    monkeypatch.setenv("JENKINS_USER", "admin")
    monkeypatch.setenv("JENKINS_TOKEN", "token")

    resp = _make_response(
        201, "", headers={"Location": "http://jenkins.example.com/queue/item/42/"}
    )

    with patch("src.connectors.jenkins_connector.httpx.AsyncClient") as mock_cls:
        instance = MagicMock()
        instance.post = AsyncMock(return_value=resp)
        mock_cls.return_value = instance

        result = await connector.execute_tool(
            "jenkins__trigger_build", {"job_name": "my-job"}
        )

    data = json.loads(result)
    assert data["queued"] is True
    assert "queue/item/42" in data["queue_item_url"]
