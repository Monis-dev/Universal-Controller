#!/usr/bin/env bash
set -e

python3 -m venv venv_mac
source venv_mac/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-mac.txt pyinstaller

pyinstaller --noconfirm --onedir --windowed \
  --name "UniversalController" \
  --osx-bundle-identifier "com.monisdev.universalcontroller" \
  --add-data "*.py:." \
  --add-data "core:core" \
  --add-data "modes:modes" \
  --collect-all "cv2" \
  --collect-data "mediapipe" \
  --collect-binaries "mediapipe" \
  --collect-data "wordfreq" \
  --hidden-import "Quartz" \
  --hidden-import "AppKit" \
  --hidden-import "ApplicationServices" \
  --hidden-import "objc" \
  --exclude-module "jax" \
  --exclude-module "jaxlib" \
  universal_controller.py

/usr/libexec/PlistBuddy -c "Add :NSCameraUsageDescription string 'Universal Controller needs camera access to track hand gestures.'" \
  "dist/UniversalController.app/Contents/Info.plist" || \
/usr/libexec/PlistBuddy -c "Set :NSCameraUsageDescription 'Universal Controller needs camera access to track hand gestures.'" \
  "dist/UniversalController.app/Contents/Info.plist"

codesign --force --deep --sign - "dist/UniversalController.app"

mkdir -p dist/dmg
cp -R "dist/UniversalController.app" dist/dmg/
ln -s /Applications dist/dmg/Applications

hdiutil create -volname "Universal Controller" \
  -srcfolder dist/dmg \
  -ov -format UDZO \
  "UniversalController-v0.1.0-alpha-macOS.dmg"
