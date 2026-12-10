#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "$0")" && pwd)
install_options=(--activate)
models=false
dry=false
for option in "$@"; do
    case "$option" in
        --escritorio) install_options=(--desktop) ;;
        --modelos) models=true ;;
        --simular) dry=true ;;
        -h|--help)
            printf '%s\n' 'Uso: bash instalar.sh [--escritorio] [--modelos] [--simular]' \
                '  --escritorio  Aplica el fondo, colores, barra y widgets.' \
                '  --modelos     Descarga los modelos de IA y voz.' \
                '  --simular    Enumera los archivos que se instalarían.'
            exit 0 ;;
        *) printf 'Opción desconocida: %s\n' "$option" >&2; exit 2 ;;
    esac
done

if "$dry"; then
    exec python3 "$root/install.py" --dry-run
fi

if (( EUID == 0 )); then
    printf '%s\n' 'Ejecuta el instalador como usuario normal dentro de Plasma.' >&2
    exit 1
fi

missing=()
required=(python3 qdbus6 systemctl kbuildsycoca6 gtk-launch)
if [[ "${install_options[0]}" == --desktop ]]; then
    required+=(plasma-apply-colorscheme plasma-apply-desktoptheme kwriteconfig6)
fi
if "$models"; then
    required+=(curl sha256sum llama-server whisper-cli pw-record pw-play)
fi
for tool in "${required[@]}"; do
    if ! command -v "$tool" >/dev/null; then missing+=("$tool"); fi
done
if (("${#missing[@]}")); then
    printf 'Instala estas utilidades antes de continuar: %s\n' "${missing[*]}" >&2
    exit 1
fi
if ! python3 -c 'from PyQt6 import QtWidgets; from gi.repository import Gio; import PIL' >/dev/null 2>&1; then
    printf '%s\n' 'Instala PyQt6, PyGObject y Pillow para el Python del sistema.' >&2
    exit 1
fi
if ! qdbus6 org.kde.plasmashell /PlasmaShell >/dev/null 2>&1; then
    printf '%s\n' 'Abre una sesión de KDE Plasma 6 antes de instalar.' >&2
    exit 1
fi
if [[ "${XDG_SESSION_TYPE:-}" != wayland ]]; then
    printf '%s\n' 'Taller está diseñado para Plasma 6 en Wayland.' >&2
    exit 1
fi

python3 "$root/install.py" "${install_options[@]}"
if "$models"; then
    bash "$root/tools/install-models.sh"
fi
printf '%s\n' 'Listo. Busca «Cuaderno del Taller» en el menú de aplicaciones.'
