#!/usr/bin/env bash
# Remove TypeR for PhotoCraft: menu entry, icon, the typer-pc link, and PhotoCraft's connection
# settings (restored to what they were before install.sh). Your styles and settings stay in
# ~/.config/typer-photocraft/.
set -euo pipefail
exec bash "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/install.sh" --uninstall
