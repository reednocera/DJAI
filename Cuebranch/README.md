# Cuebranch for macOS

Download Cuebranch.zip from the newest **Cuebranch** release at https://github.com/reednocera/DJAI/releases. Unzip it and open Cuebranch.app. Close any earlier Cuebranch before opening the new copy. The app installs in your home Applications folder without admin privileges. Launch that copy from Finder, Spotlight or the Dock. The universal build requires macOS 13 or newer and is ad hoc signed. Apple notarization is not configured. If macOS blocks first launch, verify the source and use Apple's Privacy & Security controls.

## Automatic updates

The first launch offers GitHub connection through the bundled official GitHub CLI. Sign into an account with read access to reednocera/DJAI. This uses the standard GitHub CLI authorization and credential store. Choose Later to work offline. Use Cuebranch → Connect GitHub or Check for Updates to retry. The app checks at startup and every five minutes. The title changes when an update is ready. Close the last window or quit, then reopen. A staged update is applied before the map opens. A new release published while the app is closed will first download during the next online session.

GitHub Actions tests each main-branch change under Cuebranch/ or its workflow and builds a universal release tagged cuebranch-N. Existing DJAI tags and default release selection are independent. The updater only accepts a newer Cuebranch release from that private repository. It compares the ZIP against the SHA-256 digest supplied by the GitHub API, then checks the macOS signature, identifier and build number. Trust depends on the repository's release writers and GitHub account security. The signature is not Apple Developer ID. To roll back code, revert it on main to publish a higher numbered build.

## Data and use

Only manually entered songs and transitions are shown. Select a song to follow the next two branches. Use Mix from for incoming links and click a note to edit. The app stores your map in ~/Library/Application Support/Cuebranch/map.json. Updates never upload the map or read another app's database. Back up the file with Cuebranch closed. The optional standalone HTML edition uses separate browser storage.

## Development

Run node test.cjs with Playwright and CHROME set to a Chromium executable. Run bash test-update.sh for isolated deployment fixtures on Linux. On a Mac with Xcode Command Line Tools, bash build.sh 2 builds and checks a local app and produces dist/Cuebranch.zip. Release builds get their number from GitHub Actions. See ../.github/workflows/cuebranch.yml.
