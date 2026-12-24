# Security Policy

## Reporting a vulnerability

Use **GitHub's private vulnerability reporting** (Security tab → Report a
vulnerability): no public issue, no disclosure until we ship the fix.

You can also write to **hola@achander.com** (subject: `[security]`) if you prefer
email. Either channel reaches the maintainer directly.

## What counts

Anything that makes the toolkit misreport, leak, or trust something it
should not: a finding the engine misses BY DESIGN is not a vulnerability
(the honesty note in every report covers what automation cannot see);
an injection via a scanned URL, a tampered evidence pack, or a way to
bypass the sha256 canonicalization IS.

## Supported versions

The latest tagged release (and the npm launcher of the same version). We
ship fixes fast: the engine is the product's core and every release goes
out the same day the fix does.

## Trust boundaries

The core library and CLI use the Python standard library. The local MCP
server processes tool requests from its host over stdio. Its permissions
are those of the running account. Limit that account to the project and
review tool requests that read files, write output or contact a service.
The hosted SaaS uses a separate codebase and incident process.

### Session files and reports

Treat Playwright storage state as a credential. Use a short-lived,
least-privileged test account. Keep session files outside the checkout
and shared folders with access restricted to their owner. The browser
uses this state to authenticate requests to the audited site. Run form
tests only on authorized fixtures. Revoke the session and delete the
local state after the run. If it was shared, revoke it immediately.

Reports, snapshots, screenshots, traces and evidence packs can contain
authenticated text, URLs, identifiers and input documents. Inspect and
redact a separate sharing copy. Keep originals private and delete them
when their agreed retention period ends. A digest does not encrypt data.

### External services

Audits fetch requested resources. The optional Nu validator sends the
selected URL or document HTML to the configured endpoint, by default
https://validator.w3.org/nu/. Use a trusted self-hosted validator for
sensitive documents or leave validation disabled. Local OCR uses only
explicitly supplied files. Do not send session files in bug reports.

Network egress policy: redirect hops to private networks are always
blocked. The URL the user typed is explicit intent and is never blocked by
default; operators running the engine behind untrusted prompts (public MCP
endpoints) can set `A11Y_FORBID_PRIVATE_ORIGIN` to reject initial URLs
that resolve to private, loopback or metadata networks too. One semantics
everywhere: the flag is active with any non-empty value except `0` (unset,
empty or `0` deactivates it). It covers every fetch path — audits, the Nu
validator endpoint, live record verification and caption downloads — and
with it active the MCP caption tool never reads local files.

### Releases

Publish version tags only after successful CI and precision checks for
the same commit. Release checks use read permissions. The Marketplace
credential is for the publishing step only. Rotate it after suspected
exposure and use the minimum Marketplace scope. Maintain immutable
action references when updating workflows. See [release checks](docs/AUDIT-2026-12.md).
