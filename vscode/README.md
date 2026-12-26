# Achander for VS Code

Audit the open HTML file or your current Git changes against WCAG 2.2.
Findings land in the **Problems** panel with criterion, severity and
remediation, anchored at the element's real line and column (`locations` from
the engine). Component and template files (`.vue`, `.astro`, `.tsx`…) audit in
fragment mode: element findings with their lines, no phantom page signals.

In Problems, expand a finding to navigate additional reported locations. Select a linked criterion number to open its W3C Understanding guide.

- **Audit current file**: Command Palette → `a11y: Audit current file`
- **Audit what changed** runs `audit --changed` in the workspace. It checks HTML
  files changed since `HEAD`, including untracked files. High and medium findings
  block the audit. Open the **Problems** panel to find the affected files.

Runs the self-contained npm package with the SAME version as the
extension (`npx -y @kinti/a11y-toolkit@<extension-version>`): the pure-stdlib Python engine ships inside it — only `python3` (≥3.9) must
exist on the machine. No settings, no telemetry.

Install a `.vsix` from the Command Palette with **Extensions: Install from
VSIX…**. [GitHub Releases](https://github.com/kinti/achander/releases)

## Package & publish (maintainer)

```bash
cp LICENSE vscode/LICENSE
cd vscode && npx --yes @vscode/vsce package --no-dependencies   # → .vsix
# Publish: npx --yes @vscode/vsce publish (needs a publisher account "kinti" on the
# Marketplace). Until then: "Install from VSIX" works for anyone.
```
