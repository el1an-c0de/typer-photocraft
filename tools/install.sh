#!/usr/bin/env bash
# Install TypeR for PhotoCraft for the current user (no root, nothing copied: it runs from here).
#   tools/install.sh              install / update
#   tools/install.sh --uninstall  remove what this script installed (keeps your data)
# Installs:
#   ~/.local/share/applications/io.github.typer.PhotoCraft.desktop  (menu entry + actions; also
#       lets the desktop portal recognise TypeR for its global shortcuts)
#   ~/.local/share/icons/hicolor/scalable/apps/io.github.typer.PhotoCraft.svg
#   ~/.local/bin/typer-pc  (link, for custom shortcuts)
#   a Flatpak override of PhotoCraft (environment variables) so that PhotoCraft always opens with
#   the control channel, however it is started: TypeR then never needs to start it itself.
#   Skip it with --no-photocraft. Folder PhotoCraft may open/save pages in: $TYPER_PC_ROOT
#   (default ~/Documents). Port: $TYPER_PC_PORT (default 7878).
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
APP_ID="io.github.typer.PhotoCraft"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
DESKTOP="$DATA/applications/$APP_ID.desktop"
ICON="$DATA/icons/hicolor/scalable/apps/$APP_ID.svg"
BIN_LINK="$HOME/.local/bin/typer-pc"
PC_ID="ai.storyteller.photocraft"
PORT="${TYPER_PC_PORT:-7878}"
ROOT="${TYPER_PC_ROOT:-$HOME/Documents}"
TOKEN_DIR="$HOME/.var/app/$PC_ID/config/typer"
PC_VARS=(PHOTOCRAFT_CONTROL_PORT PHOTOCRAFT_CONTROL_TOKEN_FILE PHOTOCRAFT_AUTOMATION_READ_ROOT
         PHOTOCRAFT_AUTOMATION_WRITE_ROOT)

refresh() {
  command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA/applications" || true
  command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$DATA/icons/hicolor" || true
  command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
}

if [ "${1:-}" = "--uninstall" ]; then
  rm -f -- "$DESKTOP" "$ICON"
  if flatpak info "$PC_ID" >/dev/null 2>&1; then
    for var in "${PC_VARS[@]}"; do
      flatpak override --user --unset-env="$var" "$PC_ID"
    done
  fi
  if [ -L "$BIN_LINK" ] && [ "$(readlink -f "$BIN_LINK")" = "$HERE/bin/typer-pc" ]; then
    rm -f -- "$BIN_LINK"
  fi
  refresh
  echo "TypeR uninstalled. Your styles and settings stay in ~/.config/typer-photocraft/."
  exit 0
fi

if ! python3 -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); from gi.repository import Adw' 2>/dev/null; then
  echo "Missing Python GTK 4 / libadwaita bindings (Arch/CachyOS: sudo pacman -S python-gobject gtk4 libadwaita)." >&2
  exit 1
fi
if ! flatpak info ai.storyteller.photocraft >/dev/null 2>&1; then
  echo "Warning: the PhotoCraft Flatpak (ai.storyteller.photocraft) is not installed." >&2
fi

chmod +x "$HERE/bin/typer-photocraft" "$HERE/bin/typer-pc"
mkdir -p "$(dirname "$DESKTOP")" "$(dirname "$ICON")" "$(dirname "$BIN_LINK")"
install -m 644 "$HERE/data/$APP_ID.svg" "$ICON"

PC="\"$HERE/bin/typer-pc\""
{
  cat <<DESK
[Desktop Entry]
Type=Application
Name=TypeR for PhotoCraft
GenericName=Manga typesetting
Comment=Paste script lines into PhotoCraft speech bubbles with their style
Comment[es]=Pega las líneas del guion en los globos de PhotoCraft con su estilo
Exec="$HERE/bin/typer-photocraft"
Icon=$APP_ID
Terminal=false
Categories=Graphics;
Keywords=manga;comic;typesetting;lettering;photocraft;
StartupWMClass=$APP_ID
StartupNotify=true
Actions=paste;apply;insert;center;next;prev;size-up;size-down;next-page;multi;
DESK
  while IFS='|' read -r id en es; do
    printf '\n[Desktop Action %s]\nName=%s\nName[es]=%s\nExec=%s %s\n' "$id" "$en" "$es" "$PC" "$id"
  done <<'ACTIONS'
paste|Paste line|Pegar línea
apply|Apply text and style|Aplicar texto y estilo
insert|Insert text only|Insertar solo el texto
center|Center|Centrar
next|Next line|Línea siguiente
prev|Previous line|Línea anterior
size-up|Increase text size|Aumentar tamaño del texto
size-down|Decrease text size|Disminuir tamaño del texto
next-page|Next page|Página siguiente
multi|Toggle multi-bubble mode|Alternar modo multiglobo
ACTIONS
} > "$DESKTOP"
chmod 644 "$DESKTOP"
if [ ! -e "$BIN_LINK" ] || [ -L "$BIN_LINK" ]; then
  ln -sfn "$HERE/bin/typer-pc" "$BIN_LINK"
fi
refresh
echo "TypeR installed: open \"TypeR for PhotoCraft\" from the application menu."

if [ "${1:-}" != "--no-photocraft" ] && flatpak info "$PC_ID" >/dev/null 2>&1; then
  if [ ! -d "$ROOT" ]; then
    echo "TYPER_PC_ROOT=$ROOT does not exist: PhotoCraft would refuse to start. Nothing changed in PhotoCraft." >&2
    exit 1
  fi
  mkdir -p "$TOKEN_DIR"
  chmod 700 "$TOKEN_DIR"
  flatpak override --user \
    --env=PHOTOCRAFT_CONTROL_PORT="$PORT" \
    --env=PHOTOCRAFT_CONTROL_TOKEN_FILE="$TOKEN_DIR/control.token" \
    --env=PHOTOCRAFT_AUTOMATION_READ_ROOT="$ROOT" \
    --env=PHOTOCRAFT_AUTOMATION_WRITE_ROOT="$ROOT" \
    "$PC_ID"
  echo "PhotoCraft now always opens with TypeR's control channel (port $PORT, pages in $ROOT)."
  echo "If PhotoCraft is open, close it and open it again once."
fi
