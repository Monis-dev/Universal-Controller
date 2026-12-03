#!/usr/bin/env bash
set -euo pipefail

APP_NAME="UniversalController"
VERSION="v0.1.0-alpha"
BUNDLE_ID="com.monisdev.universalcontroller"
DMG_NAME="${APP_NAME}-${VERSION}-macOS.dmg"

# 1. Clean previous build artifacts
rm -rf build dist venv_mac entitlements.plist "${DMG_NAME}"

# 2. Create virtual environment using Homebrew Python 3.10 (with Tcl/Tk)
python3 -m venv venv_mac
source venv_mac/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-mac.txt pyinstaller

# Verify tkinter and cv2 are available before bundling
python -c "import tkinter, _tkinter, cv2, mediapipe; print('All core modules verified')"

# 3. Create entitlements required for Python, OpenCV, MediaPipe, and PyObjC on Apple Silicon
cat << 'EOF' > entitlements.plist
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>com.apple.security.cs.allow-unsigned-executable-memory</key>
    <true/>
    <key>com.apple.security.cs.disable-library-validation</key>
    <true/>
    <key>com.apple.security.device.camera</key>
    <true/>
</dict>
</plist>
EOF

# 4. Build .app bundle with PyInstaller
pyinstaller --noconfirm --onedir --windowed \
  --name "${APP_NAME}" \
  --osx-bundle-identifier "${BUNDLE_ID}" \
  --osx-entitlements-file "entitlements.plist" \
  --add-data "*.py:." \
  --add-data "core:core" \
  --add-data "modes:modes" \
  --collect-all "cv2" \
  --collect-all "tkinter" \
  --collect-data "mediapipe" \
  --collect-binaries "mediapipe" \
  --collect-data "wordfreq" \
  --collect-data "langcodes" \
  --hidden-import "tkinter" \
  --hidden-import "_tkinter" \
  --hidden-import "Quartz" \
  --hidden-import "AppKit" \
  --hidden-import "ApplicationServices" \
  --hidden-import "objc" \
  --exclude-module "jax" \
  --exclude-module "jaxlib" \
  universal_controller.py

APP_BUNDLE="dist/${APP_NAME}.app"
PLIST="${APP_BUNDLE}/Contents/Info.plist"

# 5. Add Camera and Accessibility privacy descriptions to Info.plist BEFORE signing
/usr/libexec/PlistBuddy -c "Add :NSCameraUsageDescription string 'Universal Controller needs camera access to track hand gestures.'" \
  "${PLIST}" 2>/dev/null || \
/usr/libexec/PlistBuddy -c "Set :NSCameraUsageDescription 'Universal Controller needs camera access to track hand gestures.'" \
  "${PLIST}"

/usr/libexec/PlistBuddy -c "Add :NSAccessibilityUsageDescription string 'Universal Controller needs Accessibility permissions to control the cursor and keyboard.'" \
  "${PLIST}" 2>/dev/null || \
/usr/libexec/PlistBuddy -c "Set :NSAccessibilityUsageDescription 'Universal Controller needs Accessibility permissions to control the cursor and keyboard.'" \
  "${PLIST}"

# 6. Bottom-up ad-hoc signing so every .dylib, .so, and Tcl/Tk binary has a valid ARM64 signature
find "${APP_BUNDLE}" -type f \( -name "*.dylib" -o -name "*.so" \) -exec codesign --force --sign - --entitlements entitlements.plist {} +
codesign --force --sign - --entitlements entitlements.plist "${APP_BUNDLE}/Contents/MacOS/${APP_NAME}"
codesign --force --sign - --entitlements entitlements.plist "${APP_BUNDLE}"

# Verify code signature integrity before packaging
codesign --verify --deep --strict --verbose=2 "${APP_BUNDLE}"

# 7. Package into DMG using ditto to preserve framework symlinks
mkdir -p dist/dmg
ditto "${APP_BUNDLE}" "dist/dmg/${APP_NAME}.app"
ln -s /Applications dist/dmg/Applications

hdiutil create -volname "Universal Controller" \
  -srcfolder dist/dmg \
  -ov -format UDZO \
  "${DMG_NAME}"