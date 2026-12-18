#!/usr/bin/env bash
# Install Apptainer without root, for the Apptainer runner (config.apptainer.toml) on a host
# where it is not provided (e.g. an HPC login node). Uses the project's unprivileged installer
# from a release tag, not from `main`, so what runs is reviewable and reproducible.
#
# Usage: install-apptainer.sh [--no-bashrc]
# Override with APPTAINER_VERSION (default below) and APPTAINER_PREFIX (default ~/local).
set -euo pipefail

VERSION="${APPTAINER_VERSION:-1.6.1}"
PREFIX="${APPTAINER_PREFIX:-$HOME/local}"
UPDATE_BASHRC=true
[ "${1:-}" = "--no-bashrc" ] && UPDATE_BASHRC=false

# Already installed at this version: nothing to do.
if [ -x "$PREFIX/bin/apptainer" ] && "$PREFIX/bin/apptainer" --version | grep -qw "$VERSION"; then
  echo "apptainer $VERSION already installed in $PREFIX"
else
  for cmd in curl rpm2cpio cpio; do  # needed by the unprivileged installer
    command -v "$cmd" >/dev/null || { echo "$cmd not found in PATH" >&2; exit 1; }
  done
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  # download first, so that a failed download is not executed half-way
  curl -fsSL -o "$tmp/install-unprivileged.sh" \
    "https://raw.githubusercontent.com/apptainer/apptainer/v$VERSION/tools/install-unprivileged.sh"
  bash "$tmp/install-unprivileged.sh" -v "$VERSION" "$PREFIX"
fi

export PATH="$PREFIX/bin:$PATH"
if $UPDATE_BASHRC; then
  line="export PATH=\"$PREFIX/bin:\$PATH\""
  grep -qxF "$line" ~/.bashrc 2>/dev/null || echo "$line" >> ~/.bashrc
fi

apptainer --version
