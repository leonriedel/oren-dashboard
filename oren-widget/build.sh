#!/bin/bash
# Builds the OREN desktop widget and installs it into ~/Applications.
#   cd ~/Downloads/oren-dashboard/oren-widget && bash build.sh
# Needs Xcode (App Store). The widget key comes from OREN → THE PLAN → WOCHE → MAC-WIDGET VERBINDEN.
set -e
cd "$(dirname "$0")"

if ! xcodebuild -version >/dev/null 2>&1; then
  echo "Xcode ist noch nicht bereit. Öffne Xcode einmal, bestätige die Lizenz und führe dann aus:"
  echo "  sudo xcode-select -s /Applications/Xcode.app/Contents/Developer"
  exit 1
fi

CFG=Widget/Config.swift
if [ ! -f "$CFG" ] || [ "$1" = "--new-key" ]; then
  # take the key straight from the clipboard if it is there (copy it in OREN, then run this script)
  KEY=$(pbpaste 2>/dev/null | tr -d '[:space:]')
  if ! printf '%s' "$KEY" | grep -Eq '^[a-f0-9]{64}$'; then
    printf "Widget-Schlüssel einfügen (wird nicht angezeigt) und Enter drücken: "
    read -r -s RAW; echo
    KEY=$(printf '%s' "$RAW" | tr -d '[:space:]')
    if ! printf '%s' "$KEY" | grep -Eq '^[a-f0-9]{64}$'; then
      echo "Das ist kein Widget-Schlüssel: angekommen sind ${#KEY} Zeichen, erwartet werden 64 (nur Ziffern und a–f)."
      echo "Klicke in OREN auf KOPIEREN und starte dieses Skript direkt danach noch einmal."
      exit 1
    fi
  else
    echo "Schlüssel aus der Zwischenablage übernommen."
  fi
  printf 'enum Config {\n    static let token = "%s"\n    static let endpoint = "https://www.riedel.ai/api/widget"\n}\n' "$KEY" > "$CFG"
  chmod 600 "$CFG"
fi

echo "Baue … (beim ersten Mal ein bis zwei Minuten)"
# a new build number every time: macOS only re-reads the list of widgets when the version changes
if ! xcodebuild -project OREN.xcodeproj -target ORENPlan -configuration Release SYMROOT="$PWD/build" OBJROOT="$PWD/build/obj" CURRENT_PROJECT_VERSION="$(date +%Y%m%d%H%M)" build > build.log 2>&1; then
  echo "Der Bau ist fehlgeschlagen. Die Fehler:"
  grep -E "error|Error|fatal" build.log | head -30
  echo "(alles in oren-widget/build.log)"
  exit 1
fi

APP="$HOME/Applications/ORENPlan.app"
mkdir -p "$HOME/Applications"
pkill -x ORENPlan 2>/dev/null || true
rm -rf "$APP"
cp -R build/Release/ORENPlan.app "$APP"
# only one copy may exist, otherwise macOS can keep showing the widgets of the other one
LSREG=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
"$LSREG" -u "$PWD/build/Release/ORENPlan.app" >/dev/null 2>&1 || true
rm -rf build/Release/ORENPlan.app build/Release/ORENWidget.appex
"$LSREG" -f "$APP" >/dev/null 2>&1 || true
killall chronod NotificationCenter 2>/dev/null || true
sleep 2
open "$APP"
echo "Fertig. Rechtsklick auf den Schreibtisch → Widgets bearbeiten → nach OREN suchen."
