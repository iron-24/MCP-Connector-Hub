# mcp-connector-hub

A modular MCP server where each integration (GitHub, GitLab, Jenkins) is a self-contained connector plugin. Connect your MCP client to all three services through a single server process, and add new integrations by copying one template file and implementing one interface.

## What this is

`mcp-connector-hub` runs as a stdio MCP server. Each connector declares its own tools, validates its own credentials at startup, and handles its own API calls. The core registry wires everything together — you never edit the core to add a new service. The goal is a clean, community-friendly repo where contributors can ship a new connector with minimal surface area.

---

## Quickstart

```bash
git clone https://github.com/your-org/mcp-connector-hub.git
cd mcp-connector-hub

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

cp .env.example .env
# Fill in your tokens in .env

cp config.example.yaml config.yaml
# Set enabled: true for each connector you want, fill in URLs

python src/server.py
```

The server logs active connectors and total tool count on startup, then waits for MCP messages on stdio.

---

## Connecting to an MCP client

### VS Code (Copilot / MCP extension)

Add to `.vscode/mcp.json` in your workspace, or to your user `settings.json` under `"mcp"`:

```json
{
  "mcpServers": {
    "connector-hub": {
      "command": "python",
      "args": ["src/server.py"],
      "cwd": "/absolute/path/to/mcp-connector-hub",
      "env": {
        "GITHUB_TOKEN": "${env:GITHUB_TOKEN}",
        "GITLAB_URL": "${env:GITLAB_URL}",
        "GITLAB_TOKEN": "${env:GITLAB_TOKEN}",
        "JENKINS_URL": "${env:JENKINS_URL}",
        "JENKINS_USER": "${env:JENKINS_USER}",
        "JENKINS_TOKEN": "${env:JENKINS_TOKEN}"
      }
    }
  }
}
```

### Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) or `%APPDATA%\Claude\claude_desktop_config.json` (Windows):

```json
{
  "mcpServers": {
    "connector-hub": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": ["/absolute/path/to/mcp-connector-hub/src/server.py"]
    }
  }
}
```

> **Tip:** Use the full path to the virtualenv `python` binary so the server uses the right dependencies regardless of shell PATH.

---

## Available connectors

| Connector | Tools | Required env vars |
|-----------|-------|-------------------|
| `github` | `github__list_repos`, `github__get_file`, `github__search_code`, `github__list_open_issues` | `GITHUB_TOKEN` |
| `gitlab` | `gitlab__list_projects`, `gitlab__get_file`, `gitlab__list_pipelines`, `gitlab__get_pipeline_jobs`, `gitlab__search_code` | `GITLAB_URL`, `GITLAB_TOKEN` |
| `jenkins` | `jenkins__list_jobs`, `jenkins__get_job_status`, `jenkins__get_build_log`, `jenkins__trigger_build` | `JENKINS_URL`, `JENKINS_USER`, `JENKINS_TOKEN` |

### Tool reference

**GitHub**
- `github__list_repos(org)` — list repos for a GitHub organization
- `github__get_file(repo, path, ref="main")` — fetch raw file content
- `github__search_code(repo, query)` — search code; returns path, URL, snippet
- `github__list_open_issues(repo, label=None)` — list open issues (PRs excluded)

**GitLab**
- `gitlab__list_projects(group=None)` — list projects; filters by group if given
- `gitlab__get_file(project_id, path, branch="main")` — fetch raw file content
- `gitlab__list_pipelines(project_id, status=None)` — list pipelines with optional status filter
- `gitlab__get_pipeline_jobs(pipeline_id, project_id)` — jobs for a specific pipeline
- `gitlab__search_code(project_id, query)` — search code blobs; returns path, startline, data

**Jenkins**
- `jenkins__list_jobs(folder=None)` — list jobs; pass folder name for nested jobs
- `jenkins__get_job_status(job_name)` — result, duration, timestamp for last build
- `jenkins__get_build_log(job_name, build_number)` — console output, last 200 lines
- `jenkins__trigger_build(job_name, params=None)` — trigger build; returns queue item URL

---

## Adding a connector

A new connector is a single Python file. Here is the full process:

**1. Copy the template**
```bash
cp src/connectors/_template.py src/connectors/myservice_connector.py
```

**2. Edit the new file**
- Rename `TemplateConnector` to `MyServiceConnector`
- Set `name`, `description`, and `required_env_vars`
- Implement `validate_credentials()` — make one cheap API call, return `True`/`False`
- Implement `get_tools()` — return one `Tool(name="myservice__action", ...)` per action
- Implement `execute_tool()` — route `tool_name` to handler methods
- Add handler methods — use `asyncio.to_thread()` for sync libraries, `await` for async ones
- Optionally implement `teardown()` to close connections

**3. Register in `registry.py`** (2 lines)
```python
# At the top with the other imports:
from src.connectors.myservice_connector import MyServiceConnector

# In CONNECTOR_CLASSES:
CONNECTOR_CLASSES: dict[str, type[ConnectorBase]] = {
    "github": GitHubConnector,
    "gitlab": GitLabConnector,
    "jenkins": JenkinsConnector,
    "myservice": MyServiceConnector,   # add this line
}
```

**4. Add an entry to `config.yaml`**
```yaml
connectors:
  myservice:
    enabled: true
    # any service-specific config keys your connector reads from self.config
```

**5. Add env vars to `.env`**
```
MYSERVICE_TOKEN=your-token-here
```

Done. The server picks up the new connector automatically on next start.

---

## Config reference

```yaml
connectors:

  github:
    enabled: true          # set false to skip entirely (no env var check)
    default_org: ""        # used when org is not passed directly to a tool

  gitlab:
    enabled: true
    url: ""                # GitLab instance URL; can also be set via GITLAB_URL env var
                           # env var takes precedence when both are set
    default_group: ""      # used when group is not passed directly to a tool

  jenkins:
    enabled: false         # disabled by default; set true to activate
    url: ""                # Jenkins base URL; can also be set via JENKINS_URL env var
```

A connector with `enabled: false` is completely ignored — its env vars are not checked and its tools are not registered.

---

## Environment variable reference

| Variable | Connector | Required | Description |
|----------|-----------|----------|-------------|
| `GITHUB_TOKEN` | github | Yes | Personal access token or fine-grained PAT with `repo` scope |
| `GITLAB_URL` | gitlab | Yes | Base URL of your GitLab instance (e.g. `https://gitlab.com`) |
| `GITLAB_TOKEN` | gitlab | Yes | Personal access token with `read_api` scope (add `write_repository` for file ops) |
| `JENKINS_URL` | jenkins | Yes | Jenkins base URL (e.g. `https://jenkins.example.com`) |
| `JENKINS_USER` | jenkins | Yes | Jenkins username for HTTP Basic auth |
| `JENKINS_TOKEN` | jenkins | Yes | Jenkins API token (generate in Jenkins → User → Configure → API Token) |
| `MCP_CONFIG_PATH` | server | No | Path to config YAML file (default: `config.yaml` in working directory) |

All variables are loaded from `.env` in the working directory via `python-dotenv`. Variables already set in the environment take precedence over `.env`.

---

## Running tests

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run all tests
pytest

# Run with verbose output
pytest -v

# Run a single connector's tests
pytest tests/test_github_connector.py -v

# Run with coverage (requires pytest-cov)
pip install pytest-cov
pytest --cov=src --cov-report=term-missing
```

Tests use `unittest.mock` to patch external API clients (PyGithub, python-gitlab, httpx). No real credentials or network access are needed to run the test suite.

---

## License

MIT
