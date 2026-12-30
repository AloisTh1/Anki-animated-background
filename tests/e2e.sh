#!/bin/sh
# Drives the built add-on in a throwaway Anki, off screen. Your own profile isn't opened.
# Needs Anki, uv and ffmpeg. Usage: sh tests/e2e.sh
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
base=$(mktemp -d)
trap 'rm -rf "$base"' EXIT
cd "$repo"
rm -f dist/*.ankiaddon
uv run --frozen python package.py > "$base/package.log" || { cat "$base/package.log"; exit 1; }
export BG_PACKAGE="$(ls "$repo"/dist/*.ankiaddon)" BG_MEDIA="$base/my media" BG_OUT="${BG_OUT:-$base}"
mkdir -p "$BG_MEDIA" "$base/addons21/AnkiAnimatedBackground" "$base/addons21/bg_e2e"
python3 -m zipfile -e "$BG_PACKAGE" "$base/addons21/AnkiAnimatedBackground"
cp tests/e2e_driver.py "$base/addons21/bg_e2e/__init__.py"

# Red, green, then blue, 2 s each, inside a white border: the test reads what is on screen.
video="color=red:s=640x480:d=2[r];color=lime:s=640x480:d=2[g];color=blue:s=640x480:d=2[b];[r][g][b]concat=n=3,drawbox=t=40:c=white"
for file in colors.mp4 colors.webm; do
  ffmpeg -v error -f lavfi -i sine=d=6 -filter_complex "$video" -r 25 -pix_fmt yuv420p "$BG_MEDIA/$file"
done
ffmpeg -v error -f lavfi -i "color=red:s=64x48:d=1:r=5[a];color=blue:s=64x48:d=1:r=5[b];[a][b]concat=n=2" "$BG_MEDIA/flash.gif"
echo "not a video" > "$BG_MEDIA/broken.mp4"

# A fresh profile would stop on the language dialog.
"$(head -1 "$(command -v anki)" | cut -c3-)" - "$base" <<'PY'
import sys
from pathlib import Path
from aqt.profiles import ProfileManager
pm = ProfileManager(Path(sys.argv[1]))
pm.setupMeta()
pm.setLang("en_US")
pm.create("Test")
PY
for part in settings restart; do
  BG_PART=$part ANKI_SINGLE_INSTANCE_KEY="bg-e2e-$$" QT_QPA_PLATFORM=offscreen PYTHONUNBUFFERED=1 \
    timeout 130 anki -b "$base" -p Test
done
