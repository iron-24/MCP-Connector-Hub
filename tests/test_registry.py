import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.registry import Registry


@pytest.fixture
def github_only_config():
    return {"connectors": {"github": {"enabled": True}}}


@pytest.fixture
def all_disabled_config():
    return {
        "connectors": {
            "github": {"enabled": False},
            "gitlab": {"enabled": False},
            "jenkins": {"enabled": False},
        }
    }


@pytest.mark.asyncio
async def test_registry_raises_on_missing_env_var(monkeypatch, github_only_config):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    reg = Registry(github_only_config)
    with pytest.raises(ValueError, match="GITHUB_TOKEN"):
        await reg.initialize()


@pytest.mark.asyncio
async def test_registry_raises_names_the_connector(monkeypatch, github_only_config):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    reg = Registry(github_only_config)
    with pytest.raises(ValueError, match="github"):
        await reg.initialize()


@pytest.mark.asyncio
async def test_registry_skips_connector_when_credentials_invalid(
    monkeypatch, github_only_config
):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")

    mock_connector = MagicMock()
    mock_connector.validate_credentials = AsyncMock(return_value=False)
    mock_connector.get_tools = MagicMock(return_value=[])
    mock_connector.required_env_vars = ["GITHUB_TOKEN"]

    mock_cls = MagicMock(return_value=mock_connector)
    mock_cls.required_env_vars = ["GITHUB_TOKEN"]

    with patch("src.registry.CONNECTOR_CLASSES", {"github": mock_cls}):
        reg = Registry(github_only_config)
        await reg.initialize()

    assert len(reg._connectors) == 0


@pytest.mark.asyncio
async def test_registry_skips_connector_when_validation_raises(
    monkeypatch, github_only_config
):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")

    mock_connector = MagicMock()
    mock_connector.validate_credentials = AsyncMock(
        side_effect=ConnectionError("network down")
    )
    mock_connector.get_tools = MagicMock(return_value=[])
    mock_connector.required_env_vars = ["GITHUB_TOKEN"]

    mock_cls = MagicMock(return_value=mock_connector)
    mock_cls.required_env_vars = ["GITHUB_TOKEN"]

    with patch("src.registry.CONNECTOR_CLASSES", {"github": mock_cls}):
        reg = Registry(github_only_config)
        await reg.initialize()

    assert len(reg._connectors) == 0


@pytest.mark.asyncio
async def test_registry_collects_tools_from_active_connectors(
    monkeypatch, github_only_config
):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")

    fake_tool = MagicMock()
    fake_tool.name = "github__list_repos"

    mock_connector = MagicMock()
    mock_connector.validate_credentials = AsyncMock(return_value=True)
    mock_connector.get_tools = MagicMock(return_value=[fake_tool])
    mock_connector.required_env_vars = ["GITHUB_TOKEN"]

    mock_cls = MagicMock(return_value=mock_connector)
    mock_cls.required_env_vars = ["GITHUB_TOKEN"]

    with patch("src.registry.CONNECTOR_CLASSES", {"github": mock_cls}):
        reg = Registry(github_only_config)
        await reg.initialize()

    tools = reg.get_all_tools()
    assert len(tools) == 1
    assert tools[0].name == "github__list_repos"


@pytest.mark.asyncio
async def test_get_connector_for_tool_returns_correct_connector(
    monkeypatch, github_only_config
):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")

    fake_tool = MagicMock()
    fake_tool.name = "github__list_repos"

    mock_connector = MagicMock()
    mock_connector.validate_credentials = AsyncMock(return_value=True)
    mock_connector.get_tools = MagicMock(return_value=[fake_tool])
    mock_connector.required_env_vars = ["GITHUB_TOKEN"]

    mock_cls = MagicMock(return_value=mock_connector)
    mock_cls.required_env_vars = ["GITHUB_TOKEN"]

    with patch("src.registry.CONNECTOR_CLASSES", {"github": mock_cls}):
        reg = Registry(github_only_config)
        await reg.initialize()

    assert reg.get_connector_for_tool("github__list_repos") is mock_connector


def test_get_connector_for_tool_raises_on_unknown_tool():
    reg = Registry({"connectors": {}})
    with pytest.raises(KeyError, match="github__list_repos"):
        reg.get_connector_for_tool("github__list_repos")


@pytest.mark.asyncio
async def test_teardown_called_on_all_active_connectors(
    monkeypatch, github_only_config
):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token")

    mock_connector = MagicMock()
    mock_connector.validate_credentials = AsyncMock(return_value=True)
    mock_connector.get_tools = MagicMock(return_value=[])
    mock_connector.teardown = AsyncMock()
    mock_connector.required_env_vars = ["GITHUB_TOKEN"]

    mock_cls = MagicMock(return_value=mock_connector)
    mock_cls.required_env_vars = ["GITHUB_TOKEN"]

    with patch("src.registry.CONNECTOR_CLASSES", {"github": mock_cls}):
        reg = Registry(github_only_config)
        await reg.initialize()
        await reg.teardown()

    mock_connector.teardown.assert_awaited_once()


@pytest.mark.asyncio
async def test_no_connectors_when_all_disabled(all_disabled_config):
    reg = Registry(all_disabled_config)
    await reg.initialize()
    assert reg.get_all_tools() == []
