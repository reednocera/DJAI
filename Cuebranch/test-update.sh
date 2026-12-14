#!/bin/bash
set -eu
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
export PATH="$dir:$PATH"
cat > "$dir/gh" <<'MOCK'
#!/bin/bash
if [[ $1 == auth ]]; then [[ $MODE != login ]]; exit; fi
if [[ $2 == -H ]]; then printf example; exit; fi
[[ $MODE != offline ]] || exit 1
hash=$(printf example | shasum -a 256 | awk '{print $1}')
if [[ $MODE == corrupt ]]; then hash=$(printf bad | shasum -a 256 | awk '{print $1}'); fi
echo "cuebranch-103 52 sha256:$hash"
echo "cuebranch-102 51 sha256:$hash"
echo "djai-9999 53 sha256:$hash"
MOCK
cat > "$dir/ditto" <<'MOCK'
#!/bin/bash
mkdir -p "$4/Cuebranch.app/Contents/MacOS"
touch "$4/Cuebranch.app/Contents/MacOS/Cuebranch"
chmod +x "$4/Cuebranch.app/Contents/MacOS/Cuebranch"
MOCK
cat > "$dir/plutil" <<'MOCK'
#!/bin/bash
if [[ $2 == CFBundleIdentifier ]]; then echo local.cuebranch.songmap; else echo 103; fi
MOCK
echo '[[ $MODE != unsigned ]]' > "$dir/codesign"
chmod +x "$dir"/{gh,ditto,plutil,codesign}
run() { MODE=$1 bash update.sh "$dir/gh" "$2" "$dir/updates"; }
[[ $(run login 1) == login ]]
[[ $(run ok 103) == current ]]
for failure in corrupt offline unsigned; do
  if run "$failure" 1; then exit 1; fi
  [[ ! -e "$dir/updates/103.ready" ]]
done
[[ $(run ok 100) == 'ready 103' ]]
test -x "$dir/updates/103.ready/Contents/MacOS/Cuebranch"
echo 'Update staging and failure cases passed'
