# DJAI for macOS

The desktop edition opens the existing DJAI workspace in a native macOS WebKit window. Its private local Python service starts and stops with the app. The packaged app includes Python, the interface, FFmpeg and FFprobe. A completed build opens without an account, activation key, Homebrew or a separate Python installation.

## Install from GitHub

Open [DJAI Releases](https://github.com/reednocera/DJAI/releases) while signed in to GitHub with access to the repository. Under **Apple menu → About This Mac**, choose the `arm64` ZIP for an Apple M-series chip or `x86_64` for an Intel processor.

Quit any running DJAI app. If you have an existing library, back up `~/Library/Application Support/DJAI` first and keep the previous app. Extract the downloaded ZIP and open the new `DJAI.app`. You can move it to Applications after testing. If macOS blocks the ad-hoc signed preview, go to **System Settings → Privacy & Security → Open Anyway** after attempting to open it and confirm the prompt for this app.

## Build on a Mac

A Mac is required to compile and test the `.app`. Use Python 3.12 and FFmpeg installed for the same architecture as the Mac. Apple Silicon and Intel are separate builds. The packaged minimum is macOS 13, but compatibility must be verified on the oldest macOS release you intend to support; the build machine and dependency wheels can impose a newer minimum.

Quit DJAI, save `DJAI-preparation-upgrade.zip` in Downloads, then extract it there. If Python 3.12 and FFmpeg are already installed, build and open the new version with:

```bash
cd ~/Downloads/DJAI-preparation-upgrade && bash scripts/build-mac.sh && open dist/DJAI.app
```

If the tools are missing, install them with `brew install python@3.12 ffmpeg`. The build script backs up an existing library, installs pinned Python requirements into `.venv-mac`, runs the tests, packages `dist/DJAI.app`, validates the bundled server and decoder, and writes a ZIP for your Mac's architecture. The frozen smoke test runs with Homebrew removed from PATH to check the embedded audio tools. After testing, you can move `DJAI.app` into Applications. macOS may ask for access when you select music files.

To build with GitHub Actions, run **Actions → Build macOS app → Run workflow** on the desired branch. The workflow creates separate Apple Silicon and Intel ZIP artifacts. Publishing the artifacts as release assets is a separate action.

## Desktop development

On a Mac, after building or installing `requirements-desktop.txt` in a virtual environment:

```bash
.venv-mac/bin/python -m desktop
```

The GUI uses the system WebKit engine. The service binds only to loopback on a dynamically assigned port and uses a per-launch secret session cookie. Other browser pages cannot use its API. No network port configuration is needed for normal desktop use.

Library metadata and decisions are stored in `~/Library/Application Support/DJAI/djai.sqlite3`. Logs go to `~/Library/Logs/DJAI/`. Folder imports reference the original recordings. Direct file uploads retain a managed copy in `audio-sources` for playback. Older uploads can be reconnected using Relink. See [upgrading an existing library](upgrading.md).

## Signing and distribution

The default build is a local development build with ad-hoc signing, not an Apple-notarized download. macOS Gatekeeper can block an unsigned or unnotarized downloaded app. For distribution, build with your own Developer ID Application identity set in `DJAI_CODESIGN_IDENTITY`, inspect the resulting signature, submit the ZIP through Apple's `xcrun notarytool`, then staple the accepted ticket and recreate the ZIP. Developer ID certificates and Apple notarization credentials are not included and must be configured securely on the Mac or in CI. Do not disable Gatekeeper globally.

FFmpeg redistribution obligations depend on the build you bundle. Homebrew FFmpeg may include GPL components. Review its build configuration and licenses, and provide the applicable notices/source before distributing binaries publicly. The packaging scripts prepare a development app and do not claim App Store readiness.

## Verification status

The Python desktop server and session protection can be exercised on Linux. The `.app`, WKWebView file chooser, native window lifecycle, macOS permissions, signing and notarization require validation on a Mac. No macOS binary is claimed to have been produced or tested by the Linux cloud build.

## SciPy import error in an earlier source download

An earlier build pinned SciPy 1.15.2. On an Apple Silicon Mac, that wheel failed to load with a `__DATA/__thread_bss` zero-fill section error during test collection. The current source removes SciPy and computes the same linear autocorrelation directly with NumPy FFTs. The existing audio-analysis tests and new correlation regression tests pass without SciPy installed. Do not skip the test step or modify the binary's signature to work around this error.

The preparation upgrade includes this repair and reuses Python 3.12 and FFmpeg already installed on your Mac.
