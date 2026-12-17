#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
python3 assemble.py
build=${1:-2}
[[ "$build" =~ ^[1-9][0-9]{0,12}$ ]]
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
app="$work/Cuebranch.app"
dir="$app/Contents"
mkdir -p "$dir"/{MacOS,Resources,Helpers} dist
cp index.html Cuebranch.icns update.sh 'Connect GitHub.command' "$dir/Resources/"
cp Info.plist "$dir/"
plutil -replace CFBundleVersion -string "$build" "$dir/Info.plist"
plutil -replace CFBundleShortVersionString -string "1.1.$build" "$dir/Info.plist"
for cpu in arm64 x86_64; do
  xcrun swiftc -swift-version 5 -O -target "$cpu-apple-macos13.0" -framework Cocoa -framework WebKit main.swift Updates.swift -o "$work/$cpu"
done
lipo -create "$work/arm64" "$work/x86_64" -output "$dir/MacOS/Cuebranch"
for arch in arm64 amd64; do
  name="gh_2.107.0_macOS_$arch"
  case $arch in
    arm64) hash=91e143fc21df77ec3130b7e68711f71075dd6aae330296f25fc8819a2f574fbe ;;
    amd64) hash=fdaeb8bc75e2af94ef5beb57723c9d7521e546070479dffa370f98de95f006be ;;
  esac
  curl -fsSL --retry 3 "https://github.com/cli/cli/releases/download/v2.107.0/$name.zip" -o "$work/$name.zip"
  echo "$hash  $work/$name.zip" | shasum -a 256 -c -
  unzip -p "$work/$name.zip" "$name/bin/gh" > "$work/gh-$arch"
  unzip -p "$work/$name.zip" "$name/LICENSE" > "$dir/Resources/GitHub-CLI-LICENSE"
done
lipo -create "$work/gh-arm64" "$work/gh-amd64" -output "$dir/Helpers/gh"
chmod +x "$dir/Helpers/gh" "$dir/MacOS/Cuebranch"
codesign --force --sign - "$dir/Helpers/gh"
codesign --force --sign - "$app"
codesign --verify --strict --deep "$app"
lipo "$dir/MacOS/Cuebranch" -verify_arch arm64 x86_64
lipo "$dir/Helpers/gh" -verify_arch arm64 x86_64
"$dir/Helpers/gh" --version
"$dir/MacOS/Cuebranch" --smoke-test
"$dir/MacOS/Cuebranch" --pdf-test
ditto -c -k --keepParent "$app" dist/Cuebranch.zip
