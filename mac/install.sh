#!/bin/bash
# Switchboard installer for macOS.
# Copies the app, makes a private Python environment, makes Switchboard.app (its own window),
# connects it to the Claude desktop app and Claude Code, and opens it.
# SWITCHBOARD_UNATTENDED=1 (set when Switchboard updates itself) skips opening it at the end.
set -euo pipefail
TARGET="${1:-$HOME/Applications/Switchboard}"
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/../app"; [ -d "$SRC" ] || SRC="$HERE/app"
VERSION="$(sed -n 's/^__version__ = "\([^"]*\)".*/\1/p' "$SRC/switchboard/__init__.py")"

PY=""
for c in python3.14 python3.13 python3.12 python3.11 python3.10 python3 \
         /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' 2>/dev/null; then PY="$(command -v "$c")"; break; fi
done
if [ -z "$PY" ]; then echo "Python 3.10 or newer is needed: install it from python.org (or brew install python@3.12), then run this again."; exit 1; fi

echo "Installing Switchboard to $TARGET"
mkdir -p "$TARGET"; rm -rf "$TARGET/app"; cp -R "$SRC" "$TARGET/app"
cp "$HERE/../README.md" "$TARGET/" 2>/dev/null || cp "$HERE/README.md" "$TARGET/" 2>/dev/null || true
[ -x "$TARGET/.venv/bin/python" ] || "$PY" -m venv "$TARGET/.venv"
"$TARGET/.venv/bin/python" -m pip install --quiet --disable-pip-version-check --upgrade pip
"$TARGET/.venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$TARGET/app/requirements.txt"

# Switchboard.app goes in /Applications (or ~/Applications if that isn't writable),
# so it shows in Launchpad and Spotlight and can sit in the Dock.
APPS=/Applications; [ -w "$APPS" ] || APPS="$HOME/Applications"
APP="$APPS/Switchboard.app"
echo "Making $APP"
rm -rf "$APP"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Switchboard</string>
  <key>CFBundleDisplayName</key><string>Switchboard</string>
  <key>CFBundleIdentifier</key><string>local.linework.switchboard</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>Switchboard</string>
  <key>CFBundleIconFile</key><string>Switchboard</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST

# Icon from the app's own PNG.
ICONSET="$(mktemp -d)/Switchboard.iconset"; mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s "$TARGET/app/switchboard/static/icon.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) "$TARGET/app/switchboard/static/icon.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/Switchboard.icns" || true

# macOS 26+ won't open a bundle whose executable is a shell script, so build the small native
# launcher. Newer SDKs can fail to link with older command line tools, so try a few.
build_launcher() {
  for sdk in "" /Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk /Library/Developer/CommandLineTools/SDKs/MacOSX26.sdk \
             /Library/Developer/CommandLineTools/SDKs/MacOSX15.4.sdk /Library/Developer/CommandLineTools/SDKs/MacOSX15.sdk; do
    if [ -z "$sdk" ]; then clang -O2 -o "$APP/Contents/MacOS/Switchboard" "$HERE/launcher.c" 2>/dev/null && return 0
    elif [ -d "$sdk" ]; then clang -O2 -isysroot "$sdk" -o "$APP/Contents/MacOS/Switchboard" "$HERE/launcher.c" 2>/dev/null && return 0; fi
  done
  return 1
}
if ! command -v clang >/dev/null 2>&1 || ! build_launcher; then
  echo "clang isn't available (install it with: xcode-select --install). Using a script launcher, which macOS 26+ may refuse."
  cat > "$APP/Contents/MacOS/Switchboard" <<SH
#!/bin/bash
cd "$TARGET" && exec "$TARGET/.venv/bin/python" "$TARGET/app/sb.py" app >>"\$HOME/Library/Logs/Switchboard.log" 2>&1
SH
fi
chmod +x "$APP/Contents/MacOS/Switchboard"
codesign --force --deep --sign - "$APP" 2>/dev/null || true
xattr -dr com.apple.quarantine "$TARGET" "$APP" 2>/dev/null || true
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" 2>/dev/null || true

# The old Terminal shortcut now just opens the app.
printf '#!/bin/bash\nopen "%s"\n' "$APP" > "$TARGET/Switchboard accounts.command"; chmod +x "$TARGET/Switchboard accounts.command"

"$TARGET/.venv/bin/python" "$TARGET/app/sb.py" connect
if [ -n "${SWITCHBOARD_UNATTENDED:-}" ]; then echo "Switchboard updated in $TARGET."; exit 0; fi
open "$APP"
echo "Done. Switchboard is in $APPS (drag it to the Dock to keep it handy)."
echo "Quit Claude (Cmd+Q) and reopen it to load Switchboard."
