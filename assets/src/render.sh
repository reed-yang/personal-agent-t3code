#!/bin/sh
# Render the README phone screens and the hero image from the HTML sources in
# this directory. Needs a Chromium-based browser (Google Chrome, Microsoft
# Edge or Chromium) and network access for the DM Sans web font.
#
#   sh assets/src/render.sh            # all images
#   sh assets/src/render.sh errands    # one screen
set -eu

src=$(cd "$(dirname "$0")" && pwd)
out=$(dirname "$src")

browser=${BROWSER_BIN:-}
if [ -z "$browser" ]; then
  for candidate in \
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge" \
    "/Applications/Chromium.app/Contents/MacOS/Chromium" \
    "$(command -v google-chrome 2>/dev/null || true)" \
    "$(command -v chromium 2>/dev/null || true)"; do
    if [ -n "$candidate" ] && [ -x "$candidate" ]; then browser=$candidate; break; fi
  done
fi
[ -n "$browser" ] || { echo "No Chromium-based browser found; set BROWSER_BIN." >&2; exit 1; }

shot() { # shot <html> <png> <width> <height>; transparent outside the page's own background
  "$browser" --headless --disable-gpu --hide-scrollbars --force-device-scale-factor=2 \
    --window-size="$3,$4" --virtual-time-budget=10000 --default-background-color=00000000 \
    --screenshot="$2" "file://$src/$1" >/dev/null 2>&1
  echo "wrote $2"
}

screens=${1:-errands cleanup memory}
for name in $screens; do
  shot "screen-$name.html" "$out/screen-$name.png" 393 852
done
if [ $# -eq 0 ]; then
  shot hero.html "$out/hero.png" 1056 780
fi
