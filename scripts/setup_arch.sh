#!/usr/bin/env bash
set -euo pipefail

UO_DATA_DIR="/mnt/games/Lutris/ultima-online/drive_c/Program Files (x86)/Electronic Arts/Ultima Online Classic"
if [[ ! -d "$UO_DATA_DIR" ]]; then
  ALT_UO_DATA_DIR="/mnt/games/Lutris/ultima-online/drive_c/Program Files/Electronic Arts/Ultima Online Classic"
  if [[ -d "$ALT_UO_DATA_DIR" ]]; then
    UO_DATA_DIR="$ALT_UO_DATA_DIR"
  fi
fi

CLASSICUO_SRC="$HOME/Downloads/classicuolauncher"
CLASSICUO_DIR="$HOME/apps/classicuo"
STEALTH_DIR="$HOME/apps/stealth-linux"
SERVUO_DIR="$HOME/uo-server/ServUO"

echo "==> Checking tkinter (tk) on Arch Linux..."
if ! python3 -c "import tkinter" 2>/dev/null; then
  sudo pacman -S --needed tk
fi

echo "==> Organizing ClassicUO..."
mkdir -p "$HOME/apps"
if [[ -d "$CLASSICUO_SRC" && ! -e "$CLASSICUO_DIR" ]]; then
  mv "$CLASSICUO_SRC" "$CLASSICUO_DIR"
  echo "Moved $CLASSICUO_SRC -> $CLASSICUO_DIR"
fi

if [[ -d "$CLASSICUO_DIR" ]]; then
  cat <<EOF > "$CLASSICUO_DIR/settings.json"
{
  "ultimaonlinedirectory": "$UO_DATA_DIR",
  "ip": "127.0.0.1",
  "port": 2593,
  "clientversion": "7.0.24.0"
}
EOF
  echo "Updated $CLASSICUO_DIR/settings.json"
else
  echo "Warning: $CLASSICUO_DIR not found."
fi

echo ""
echo "==> Setup summary"
echo "  UO Data:        $UO_DATA_DIR"
echo "  ServUO:         $SERVUO_DIR  (run: cd \"$SERVUO_DIR\" && mono ServUO.exe)"
echo "  ClassicUO:      $CLASSICUO_DIR"
echo "  Stealth Linux:  $STEALTH_DIR"
echo "  Trainer Script: $(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/uuot.py"
echo "  Python:         $(command -v python3)"
