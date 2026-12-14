#!/bin/bash
# Called in the background. Only a verified app goes into the staging area.
set -euo pipefail
umask 077
gh="$1"
current="$2"
updates="$3"
repo=reednocera/DJAI
export GH_HOST=github.com GH_PROMPT_DISABLED=1 GH_NO_UPDATE_NOTIFIER=1
mkdir -p "$updates"
tmp=$(mktemp -d "$updates/download.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
if ! "$gh" auth status --active --hostname github.com >/dev/null 2>&1; then echo login; exit 0; fi
"$gh" api "repos/$repo/releases?per_page=100" --jq '.[] | select(.draft == false and .prerelease == false and (.tag_name | startswith("cuebranch-"))) | .tag_name as $tag | .assets[] | select(.name == "Cuebranch.zip") | [$tag, .id, .digest] | @tsv' > "$tmp/releases"
latest=$current
while read -r tag asset hash; do
  [[ "$tag" =~ ^cuebranch-([1-9][0-9]{0,12})$ ]] || continue
  build=${BASH_REMATCH[1]}
  if (( build > latest )); then latest=$build; id=$asset; digest=$hash; fi
done < "$tmp/releases"
if (( latest <= current )); then echo current; exit 0; fi
[[ $id =~ ^[0-9]+$ && $digest =~ ^sha256:[0-9a-f]{64}$ ]]
"$gh" api -H 'Accept: application/octet-stream' "repos/$repo/releases/assets/$id" > "$tmp/release.zip"
actual=$(shasum -a 256 "$tmp/release.zip" | awk '{print $1}')
[[ "sha256:$actual" == "$digest" ]]
ditto -x -k "$tmp/release.zip" "$tmp/unpacked"
app="$tmp/unpacked/Cuebranch.app"
codesign --verify --deep --strict "$app"
[[ "$(plutil -extract CFBundleIdentifier raw -o - "$app/Contents/Info.plist")" == local.cuebranch.songmap ]]
[[ "$(plutil -extract CFBundleVersion raw -o - "$app/Contents/Info.plist")" == "$latest" ]]
[[ -x "$app/Contents/MacOS/Cuebranch" ]]
mv "$app" "$updates/.candidate-$$"
mv "$updates/.candidate-$$" "$updates/$latest.ready"
echo "ready $latest"
