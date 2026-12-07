#!/usr/bin/env bash
# Install TypeR for PhotoCraft for the current user (no root; the program runs from this folder,
# so do not move it after installing, or run install.sh again from the new place).
#   ./install.sh                  install or update
#   ./install.sh --no-photocraft  do not touch PhotoCraft's settings
#   ./uninstall.sh                remove it (= ./install.sh --uninstall)
# Installs:
#   ~/.local/share/applications/io.github.typer.PhotoCraft.desktop  menu entry + 10 actions (also
#       lets the desktop portal recognise TypeR for its global shortcuts)
#   ~/.local/share/icons/hicolor/scalable/apps/io.github.typer.PhotoCraft.svg
#   ~/.local/bin/typer-pc  (link, for custom keyboard shortcuts)
# and makes PhotoCraft always open with the connection TypeR needs, however it is started:
#   native PhotoCraft (>= 0.24, e.g. `yay -S photocraft-bin`): Edit > Preferences > AI Integrations
#       in ~/.config/photocraft/config.toml (connectAgents, controlPort, readRoot, writeRoot). The
#       previous values are kept in ~/.config/typer-photocraft/ and restored by uninstall.sh.
#   PhotoCraft Flatpak: a `flatpak override` with the PHOTOCRAFT_CONTROL_* variables.
# Options through the environment: TYPER_PC_PORT (default 7878) and TYPER_PC_ROOT, the folder
# PhotoCraft may open and save pages in (default ~/Documents; your chapters must be inside it).
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
APP_ID="io.github.typer.PhotoCraft"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"
DESKTOP="$DATA/applications/$APP_ID.desktop"
ICON="$DATA/icons/hicolor/scalable/apps/$APP_ID.svg"
BIN_LINK="$HOME/.local/bin/typer-pc"
PC_ID="ai.storyteller.photocraft"
PC_CONFIG_DIR="${PHOTOCRAFT_CONFIG_DIR:-$CONFIG/photocraft}"
BACKUP="$CONFIG/typer-photocraft/photocraft-integrations.json"
PORT="${TYPER_PC_PORT:-7878}"
ROOT="${TYPER_PC_ROOT:-$HOME/Documents}"
FLATPAK_TOKEN_DIR="$HOME/.var/app/$PC_ID/config/typer"
PC_VARS=(PHOTOCRAFT_CONTROL_PORT PHOTOCRAFT_CONTROL_TOKEN_FILE PHOTOCRAFT_AUTOMATION_READ_ROOT
         PHOTOCRAFT_AUTOMATION_WRITE_ROOT)

say() { printf '%s\n' "$*"; }
warn() { printf '⚠ %s\n' "$*" >&2; }
native_installed() { command -v photocraft >/dev/null 2>&1; }
flatpak_installed() { command -v flatpak >/dev/null 2>&1 && flatpak info "$PC_ID" >/dev/null 2>&1; }
photocraft_running() {
  local comm
  for comm in /proc/[0-9]*/comm; do
    [ "$(cat "$comm" 2>/dev/null)" = "photocraft" ] && return 0
  done
  return 1
}

refresh() {
  command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA/applications" || true
  command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$DATA/icons/hicolor" || true
  command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true
}

# Edit the [integrations] table of PhotoCraft's config.toml.
#   integrations enable PORT ROOT BACKUP  -> turn the connection on, saving the old values once
#   integrations restore BACKUP           -> put the saved values back (or the defaults)
integrations() {
  python3 - "$PC_CONFIG_DIR/config.toml" "$@" <<'PY'
import json, os, re, sys, tomllib

path, action = sys.argv[1], sys.argv[2]
KEYS = ("allowAgentControl", "connectAgents", "controlPort", "readRoot", "writeRoot")
DEFAULTS = {"allowAgentControl": True, "connectAgents": False, "controlPort": 0, "readRoot": "", "writeRoot": ""}

def toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    return json.dumps(str(v), ensure_ascii=False)  # a basic TOML string

text = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
current = tomllib.loads(text).get("integrations", {}) if text else {}

if action == "enable":
    port, root, backup = int(sys.argv[3]), sys.argv[4], sys.argv[5]
    if not os.path.exists(backup):
        os.makedirs(os.path.dirname(backup), exist_ok=True)
        with open(backup, "w", encoding="utf-8") as f:
            json.dump({k: current[k] for k in KEYS if k in current}, f, indent=2)
    wanted = {"allowAgentControl": True, "connectAgents": True, "controlPort": port,
              "readRoot": root, "writeRoot": root}
else:
    backup = sys.argv[3]
    saved = {}
    if os.path.exists(backup):
        with open(backup, encoding="utf-8") as f:
            saved = json.load(f)
    wanted = {k: saved.get(k, DEFAULTS[k]) for k in KEYS}
    if not text:
        sys.exit(0)

lines = text.splitlines()
start = next((i for i, l in enumerate(lines) if l.strip() == "[integrations]"), None)
if start is None:
    if lines and lines[-1].strip():
        lines.append("")
    lines.append("[integrations]")
    start = len(lines) - 1
end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
done = set()
for i in range(start + 1, end):
    m = re.match(r"\s*([A-Za-z0-9_]+)\s*=", lines[i])
    if m and m.group(1) in wanted:
        lines[i] = "%s = %s" % (m.group(1), toml_value(wanted[m.group(1)]))
        done.add(m.group(1))
missing = ["%s = %s" % (k, toml_value(v)) for k, v in wanted.items() if k not in done]
while end > start + 1 and not lines[end - 1].strip():
    end -= 1
lines[end:end] = missing
out = "\n".join(lines) + "\n"
tomllib.loads(out)  # never write a file PhotoCraft could not read
os.makedirs(os.path.dirname(path), exist_ok=True)
if text:
    with open(path + ".typer-bak", "w", encoding="utf-8") as f:
        f.write(text)
with open(path + ".typer-tmp", "w", encoding="utf-8") as f:
    f.write(out)
os.replace(path + ".typer-tmp", path)
if action == "restore" and os.path.exists(backup):
    os.remove(backup)
PY
}

# -- uninstall -------------------------------------------------------------------------------
if [ "${1:-}" = "--uninstall" ]; then
  rm -f -- "$DESKTOP" "$ICON"
  if [ -L "$BIN_LINK" ] && [ "$(readlink -f "$BIN_LINK")" = "$HERE/bin/typer-pc" ]; then
    rm -f -- "$BIN_LINK"
  fi
  refresh
  say "TypeR desinstalado del menú."
  if [ -f "$BACKUP" ]; then
    if photocraft_running; then
      warn "PhotoCraft está abierto: ciérralo y vuelve a ejecutar ./uninstall.sh para dejar sus preferencias como estaban."
    else
      integrations restore "$BACKUP"
      say "Preferencias de PhotoCraft (Integraciones de IA) restauradas."
    fi
  fi
  if flatpak_installed; then
    for var in "${PC_VARS[@]}"; do
      flatpak override --user --unset-env="$var" "$PC_ID" 2>/dev/null || true
    done
  fi
  say "Tus estilos y ajustes siguen en ${CONFIG}/typer-photocraft/ (bórrala si ya no los quieres)."
  exit 0
fi

# -- install ---------------------------------------------------------------------------------
if ! python3 -c 'import gi; gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); from gi.repository import Adw' 2>/dev/null; then
  warn "Faltan GTK 4 / libadwaita para Python. En CachyOS/Arch: sudo pacman -S python-gobject gtk4 libadwaita"
  exit 1
fi
if ! native_installed && ! flatpak_installed; then
  warn "No encuentro PhotoCraft (ni el paquete nativo ni el Flatpak). Instálalo, por ejemplo: yay -S photocraft-bin"
fi

chmod +x "$HERE/bin/typer-photocraft" "$HERE/bin/typer-pc" "$HERE/uninstall.sh"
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
say "TypeR instalado: ábrelo desde el menú de aplicaciones como «TypeR for PhotoCraft»."

[ "${1:-}" = "--no-photocraft" ] && exit 0
if [ ! -d "$ROOT" ]; then
  warn "La carpeta de páginas $ROOT no existe: no he cambiado nada en PhotoCraft (usa TYPER_PC_ROOT=/otra/carpeta ./install.sh)."
  exit 1
fi

status=0
if native_installed; then
  if photocraft_running; then
    warn "PhotoCraft está abierto: ciérralo y vuelve a ejecutar ./install.sh para activar la conexión con TypeR."
    status=1
  else
    integrations enable "$PORT" "$ROOT" "$BACKUP"
    say "PhotoCraft se abrirá siempre con la conexión de TypeR (puerto $PORT; páginas dentro de $ROOT)."
    say "Lo verás en PhotoCraft › Editar › Preferencias › Integraciones de IA."
  fi
fi
if flatpak_installed; then
  mkdir -p "$FLATPAK_TOKEN_DIR"
  chmod 700 "$FLATPAK_TOKEN_DIR"
  flatpak override --user \
    --env=PHOTOCRAFT_CONTROL_PORT="$PORT" \
    --env=PHOTOCRAFT_CONTROL_TOKEN_FILE="$FLATPAK_TOKEN_DIR/control.token" \
    --env=PHOTOCRAFT_AUTOMATION_READ_ROOT="$ROOT" \
    --env=PHOTOCRAFT_AUTOMATION_WRITE_ROOT="$ROOT" \
    "$PC_ID"
  say "PhotoCraft (Flatpak) se abrirá siempre con la conexión de TypeR. Si estaba abierto, ciérralo y ábrelo de nuevo."
fi
exit $status
