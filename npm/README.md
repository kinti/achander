# Achander on npm (`@kinti/a11y-toolkit`)

Zero-dependency WCAG 2.2 accessibility engine: **34 MCP tools + CLI**. This
npm package ships the Python engine (stdlib-only) inside itself and runs it
with the `python3` it finds; when no interpreter is available it falls back
to [uv](https://docs.astral.sh/uv/), which downloads one on demand — nothing
is installed globally.

## Use

```bash
npx -y -p @kinti/a11y-toolkit achander audit --url https://example.com
npx -y -p @kinti/a11y-toolkit achander pair "#1f2328" "#fbfaf7"
```

As an MCP server (stdio):

```json
{ "mcpServers": { "achander": {
    "command": "npx", "args": ["-y", "-p", "@kinti/a11y-toolkit", "a11y-toolkit-mcp"] } } }
```

## Requirements

Python at runtime, installed on demand by [uv](https://docs.astral.sh/uv/)
(`curl -LsSf https://astral.sh/uv/install.sh | sh`). If uv is missing, the
launcher prints the exact one-liner for your OS.

Prefer pure Python? `uvx --from a11y-toolkit a11y-toolkit-mcp` is the same
thing without Node. Docs: [kinti/achander](https://github.com/kinti/achander).
