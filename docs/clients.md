# Installing Achander in your MCP client

The server speaks **standard MCP over stdio** (JSON-RPC, zero dependencies,
Python 3.9+), so it runs anywhere MCP runs. The only thing that changes per
client is where the config lives. Verified formats below — if your client
accepts a `command` + `args` stdio server, it works.

The universal block every client ultimately stores:

- **command**: `uvx`
- **args**: `--from a11y-toolkit a11y-toolkit-mcp`

(`pipx install a11y-toolkit` + command `a11y-toolkit-mcp` works too.)

For the npm distribution, use `npx -y -p @kinti/a11y-toolkit a11y-toolkit-mcp`.
Add `timeoutMs: 60000` where the client supports it — rendered audits,
snapshots and scroll walks start a browser.

## Claude Code

As a plugin, straight from this repo:

```text
/plugin marketplace add kinti/achander
/plugin install a11y-toolkit@achander
```

Or as a plain MCP server:

```bash
claude mcp add achander -- uvx --from a11y-toolkit a11y-toolkit-mcp
```

## Claude Desktop / Cursor / Windsurf / Cline / ZCode / any JSON-config client

```json
{
  "mcpServers": {
    "achander": {
      "command": "uvx",
      "args": ["--from", "a11y-toolkit", "a11y-toolkit-mcp"]
    }
  }
}
```

- Claude Desktop: `claude_desktop_config.json`
- Cursor: `~/.cursor/mcp.json` (or run `cursor mcp add achander -- uvx --from a11y-toolkit a11y-toolkit-mcp`)
- Windsurf: `~/.codeium/windsurf/mcp_config.json`
- ZCode: paste the block in your MCP settings

## VS Code (Copilot / Insiders)

`.vscode/mcp.json` in the workspace:

```json
{
  "servers": {
    "achander": {
      "command": "uvx",
      "args": ["--from", "a11y-toolkit", "a11y-toolkit-mcp"]
    }
  }
}
```

## Codex CLI (OpenAI)

`~/.codex/config.toml` ([configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference)):

```toml
[mcp_servers.achander]
command = "uvx"
args = ["--from", "a11y-toolkit", "a11y-toolkit-mcp"]
```

## Gemini CLI

The repo ships `gemini-extension.json` ([extension
reference](https://google-gemini.github.io/gemini-cli/docs/extensions/reference)):

```sh
gemini extensions install https://github.com/kinti/achander
```

The extension registers the same stdio server (`uvx --from a11y-toolkit
a11y-toolkit-mcp`); install [uv](https://docs.astral.sh/uv/) or run
`pip install a11y-toolkit` first so the command resolves.

## OpenCode

`opencode.json` ([config docs](https://opencode.ai/docs/config/)):

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "achander": {
        "type": "local",
        "command": ["uvx", "--from", "a11y-toolkit", "a11y-toolkit-mcp"]
      }
    }
  }
}
```

Or the one-liner: `opencode mcp add achander -- uvx --from a11y-toolkit
a11y-toolkit-mcp` (add `--global` for user-wide). Disabled servers use
`"disabled": true`; there is no `enabled` field.

## Kimi Code CLI (Moonshot)

`~/.kimi-code/mcp.json` ([configuration files](https://www.kimi.com/code/docs/en/kimi-code-cli/configuration/config-files.html))
uses the standard `mcpServers` JSON shape:

```json
{
  "mcpServers": {
    "achander": {
      "command": "uvx",
      "args": ["--from", "a11y-toolkit", "a11y-toolkit-mcp"]
    }
  }
}
```

## Zed

`settings.json` → top-level `context_servers`
([MCP docs](https://zed.dev/docs/ai/mcp); add via Settings → AI → MCP
Servers → Add Local Server if you prefer the UI):

```json
{
  "context_servers": {
    "achander": {
      "command": "uvx",
      "args": ["--from", "a11y-toolkit", "a11y-toolkit-mcp"],
      "env": {}
    }
  }
}
```

## Continue

`config.yaml` ([MCP deep
dive](https://docs.continue.dev/customize/deep-dives/mcp); `config.json` is
deprecated):

```yaml
mcpServers:
  - name: Achander
    type: stdio
    command: uvx
    args:
      - --from
      - a11y-toolkit
      - a11y-toolkit-mcp
```

## DeepSeek

DeepSeek does not ship its own MCP client. To use DeepSeek models with MCP,
run them through a client that does — OpenCode and Claude Code both accept
custom OpenAI-compatible endpoints — and add Achander there with the
configs above.

## Verifying the install

`achander doctor` prints what this machine can run right now (interpreter,
engine, locale packs, optional extras, launchers, Chromium for the rendered
lane): no network, no browser launch. Exit 0 ready, 1 degraded, 2 critical
pieces missing.

Any client, one question to the agent:

> use a11y_toolkit: contrast of #999999 on white

You should get ratio 2.85:1 with a suggested fix. For the rendered tools
(`a11y_audit_dom`, `a11y_reflow`, `a11y_keyboard`, `a11y_scroll`,
`a11y_snapshot`), the machine running the client needs
`pip install playwright && playwright install chromium` — everything else
works with zero dependencies.
