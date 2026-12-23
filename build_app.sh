#!/bin/zsh
# Builds "YT Radio.app" in ./dist
set -eo pipefail
cd "${0:A:h}"
A="dist/YT Radio.app"; C="$A/Contents"
[ -x .venv/bin/python ] || { "${PYTHON:-python3}" -m venv .venv && .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt; }
.venv/bin/python -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Python 3.10 or newer is needed: PYTHON=/path/to/python3 ./build_app.sh"; exit 1; }
T="$(uname -m)-apple-macos14.0"
PY=$(.venv/bin/python -c 'import sys,os; print(os.path.realpath(sys.executable))')
rm -rf "$A"; mkdir -p "$C/MacOS" "$C/Resources/lib"
swiftc -O -parse-as-library -target "$T" app/main.swift -o "$C/MacOS/YTRadio"
swiftc -O -target "$T" app/musicctl.swift -o "$C/Resources/musicctl"
cp ytauth.py radio.py suggest.py row.applescript dblclick.js "$C/Resources/"
"$PY" -m pip install -q --disable-pip-version-check --target "$C/Resources/lib" -r requirements.txt
cat > "$C/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>YT Radio</string>
<key>CFBundleExecutable</key><string>YTRadio</string>
<key>CFBundleIdentifier</key><string>local.ytradio</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>LSUIElement</key><true/>
<key>NSAppleEventsUsageDescription</key><string>YT Radio plays songs in the Music app.</string>
<key>RadioPython</key><string>$PY</string>
</dict></plist>
P
codesign --force -s - "$C/Resources/musicctl"; codesign --force --deep -s - "$A"; codesign --verify --strict "$A" && echo "built $A (python: $PY)"
