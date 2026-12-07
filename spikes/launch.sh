#!/usr/bin/env bash
# Start PhotoCraft (Flatpak) with the control channel TypeR needs.
# Usage: launch.sh [root-dir]   (root-dir: folder PhotoCraft may open/save through automation)
set -euo pipefail
PORT="${TYPER_PC_PORT:-7878}"
TOKEN_DIR="$HOME/.var/app/ai.storyteller.photocraft/config/typer"
TOKEN_FILE="$TOKEN_DIR/control.token"
ROOT="${1:-$HOME/Documents}"
mkdir -p "$TOKEN_DIR"
chmod 700 "$TOKEN_DIR"
exec flatpak run ai.storyteller.photocraft \
  --control "$PORT" --control-token-file "$TOKEN_FILE" \
  --automation-read-root "$ROOT" --automation-write-root "$ROOT"
