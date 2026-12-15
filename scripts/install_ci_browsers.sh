#!/usr/bin/env bash
# GitHub-hosted Ubuntu runners only. Limit Playwright's apt transaction
# to the signed Ubuntu sources. Leave every existing source file untouched.
set -euo pipefail
test -s /etc/apt/sources.list.d/ubuntu.sources
config=$(sudo mktemp /etc/apt/apt.conf.d/99achanderXXXXXXXX)
trap 'sudo rm -f -- "$config"' EXIT
sudo tee "$config" >/dev/null <<'APT'
Dir::Etc::sourcelist "/etc/apt/sources.list.d/ubuntu.sources";
Dir::Etc::sourceparts "-";
Acquire::Retries "3";
APT
playwright install-deps "$@"
sudo rm -f -- "$config"
trap - EXIT
playwright install "$@"
