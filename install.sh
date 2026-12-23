#!/bin/zsh
# Puts the built app in /Applications, replacing an older YT Radio.
set -e
cd "${0:A:h}"
NEW="dist/YT Radio.app"; APP="/Applications/YT Radio.app"
codesign --verify --strict "$NEW" || { echo "Run ./build_app.sh first."; exit 1; }
if [ -e "$APP" ] && [ "$(defaults read "$APP/Contents/Info" CFBundleIdentifier)" != local.ytradio ]; then echo "$APP is a different app; not replacing it."; exit 1; fi
pkill -f "^$APP/Contents/MacOS/YTRadio" && sleep 1 || true
pkill -f "$APP/Contents/Resources/(radio|suggest).py" || true   # helpers left over from the old app
rm -rf "$APP"; ditto "$NEW" "$APP"; open "$APP"
echo "Installed. In Privacy & Security > Accessibility, remove the old YT Radio entry and add it again."
