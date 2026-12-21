# Interop — composing Achander with the popular MCP servers

This engine is one tool in the agent's toolbox. The recipes below compose it
with the most-used MCP servers in the ecosystem (rankings: mcp.so,
mcpservers.org, glama.ai — October 2026). Client setup for this server
itself lives in [clients.md](clients.md).

## With Playwright MCP / Chrome DevTools MCP (browser automation, #1 and top-5)

Capture the current DOM after signing in or interacting with the page.
Pass only HTML you are authorized to share with the client.

1. Navigate to the page and wait for the state you want to test.
2. Evaluate `document.documentElement.outerHTML` in the browser.
3. Pass the result as `html` to `a11y_audit_url` for static analysis.

For computed styles and layout, `a11y_audit_dom` opens the URL separately
with local Playwright. It does not inherit the browser session above.

## With GitHub MCP

Use `a11y_audit_url` or the Action’s SARIF to identify findings. Include
the criterion, issue, remediation and examples in the issue description.
If available, `source_sha256` identifies the audited HTML. Rerun the same
audit after the fix. For changes to accessible names and tab order, capture
two `a11y_snapshot` results and pass them to `a11y_diff` as `a` and `b`.

## With Filesystem MCP

Read a local HTML file and pass its contents to `a11y_audit_url` in `html`.
For a branch review, run `achander audit --changed --base main` from the
repository and save the JSON output.

## With Fetch MCP

Start with [llms.txt](../llms.txt) and the [audit report schema](audit-report.schema.json).

## With Context7 (documentation for agents)

This repo's docs are plain markdown from source (`docs/`), and the tool
catalog is generated — no drift between docs and code, which is what
documentation servers need. To use it via Context7, add the repo there
(github.com/upstash/context7 → Add your library).

## CI without MCP at all

The [GitHub Action](https://github.com/kinti/a11y-watch) and the GitLab
template in `examples/` run the same engine with the error-budget ratchet:
only NEW findings block. SARIF lands in code scanning; EARL for W3C-land.
