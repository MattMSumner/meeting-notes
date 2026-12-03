#!/bin/sh
# Builds, signs and verifies a staged NotesCapture.app before replacing capture/build/'s
# app, then runs `notes-capture check` (unless --skip-check). Failures restore the old app.
#
# Why an .app with a stable signature: macOS ties the System Audio Recording permission
# to the app's identity. A bare binary with an ad-hoc signature gets silently denied after
# every rebuild (see the spike results in plan.md). Create the signing identity once with
# scripts/create-signing-cert.sh.
#
# Why run check: the first run after a rebuild records zeros. Doing it here means that
# throwaway run never happens during a meeting.
set -e
cd "$(dirname "$0")"

SKIP_CHECK=false
case "$#:$1" in
  0:) ;;
  1:--skip-check) SKIP_CHECK=true ;;
  *) echo "Usage: $0 [--skip-check]" >&2; exit 2 ;;
esac

IDENTITY="${SIGN_IDENTITY:-meeting-notes local signing}"
APP=build/NotesCapture.app
# A path override allows synthetic installer tests without touching Launch Services.
REGISTER="${CAPTURE_LSREGISTER:-/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister}"

if ! security find-identity -v -p codesigning | grep -Fq "\"$IDENTITY\""; then
  echo "Signing identity \"$IDENTITY\" not found. Run scripts/create-signing-cert.sh first." >&2
  exit 1
fi

mkdir -p build
WORK=$(mktemp -d "$(pwd)/build/.notes-capture-install.XXXXXX")
STAGED="$WORK/NotesCapture.app"
BACKUP="$WORK/previous.app"
HAD_PREVIOUS=false
PUBLISHING=false
KEEP_WORK=false

finish() {
  result=$1
  trap - 0 HUP INT TERM
  if [ "$result" -ne 0 ]; then
    if [ -e "$BACKUP" ] || [ -L "$BACKUP" ]; then
      if ! { rm -rf "$APP" && mv "$BACKUP" "$APP"; }; then
        echo "Rollback command failed; checking recovery paths." >&2
      fi
      # A move can complete before reporting failure; reconcile both locations.
      if [ -e "$BACKUP" ] || [ -L "$BACKUP" ]; then
        echo "Rollback failed; previous installation retained at $BACKUP." >&2
        KEEP_WORK=true
      elif [ -e "$APP" ] || [ -L "$APP" ]; then
        echo "Previous installation restored at $(pwd)/$APP." >&2
        if ! "$REGISTER" -f "$APP"; then
          echo "Previous app restored, but registration failed at $(pwd)/$APP." >&2
        fi
      else
        echo "Rollback failed; previous installation not found at $BACKUP or $(pwd)/$APP." >&2
        echo "Staging retained at $WORK." >&2
        KEEP_WORK=true
      fi
    elif [ "$PUBLISHING" = true ] && [ "$HAD_PREVIOUS" = false ]; then
      if rm -rf "$APP"; then
        echo "Installation failed; no previous installation to restore. Attempted app removed." >&2
      else
        echo "Installation failed; no previous installation. Could not remove $(pwd)/$APP." >&2
        KEEP_WORK=true
      fi
    fi
  fi
  if [ "$KEEP_WORK" = false ]; then
    if ! rm -rf "$WORK"; then
      echo "Could not clean installation staging at $WORK." >&2
      result=1
    fi
  fi
  exit "$result"
}
trap 'finish "$?"' 0
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

swift build -c release
mkdir -p "$STAGED/Contents/MacOS"
cp Info.plist "$STAGED/Contents/Info.plist"
BIN_PATH=$(swift build -c release --show-bin-path)
cp "$BIN_PATH/notes-capture" "$STAGED/Contents/MacOS/notes-capture"
codesign --force --sign "$IDENTITY" "$STAGED"
codesign --verify --strict "$STAGED"

if [ -e "$APP" ] || [ -L "$APP" ]; then
  HAD_PREVIOUS=true
  mv "$APP" "$BACKUP"
fi
PUBLISHING=true
mv "$STAGED" "$APP"
"$REGISTER" -f "$APP"
if [ "$SKIP_CHECK" = false ]; then
  "$APP/Contents/MacOS/notes-capture" check
fi
echo "Installed $(pwd)/$APP"
