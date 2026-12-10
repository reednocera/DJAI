# Local SongFormer and EDMFormer on Apple Silicon

DJAI runs both music structure models on the Mac. The first setup downloads the model checkpoints and converts them into local GGUF files. Subsequent analyses read your audio from disk and run the installed models with the local Metal backend when available.

## Install

Quit DJAI before replacing the app. Open **Build DJAI.command** in the extracted source folder to build the app. It reuses an existing model configuration and runs the model installer on a first setup. To install the models separately after building the app, run the installer from the same folder.

```sh
bash scripts/setup-local-models.sh
```

The installer uses a native arm64 Terminal, Apple’s Command Line Tools, CMake, and Python 3.12. It can install CMake and Python through Homebrew when either is missing. If Apple’s tools are missing, run `xcode-select --install` once and rerun setup after installation.

Allow several gigabytes for downloads, conversion tools, and model files. The converted runtime weights use about 1.4 GB. Setup builds a separate model executable and uses a separate Python environment for checkpoint conversion. Your existing DJAI library database and app environment are untouched.

The default data directory is `~/Library/Application Support/DJAI`. If your app runs with a custom `DJAI_DATA_DIR`, use the same directory for the installer.

```sh
bash scripts/setup-local-models.sh --data-dir "/path/to/DJAI data"
```

Setup checks both model heads before writing `local-models.json`. An existing config stays in place. To select the new managed installation explicitly, rerun with `--replace-config`.

## Run the first benchmark

Open **Folder analysis**, choose the folder containing your tracks, and start the 20-file benchmark. The queue runs one model process at a time. Each process loads its own weights, so a first sample gives you a timing estimate for your Mac and tracks. Use the benchmark export to see which tracks and models finished, and to inspect model-specific errors. [First benchmark](local-benchmark.md)

SongFormer marks general song-form sections such as verse and chorus. EDMFormer marks dance arrangements such as buildup, drop, and breakdown. DJAI keeps each model’s labels and converts the reported times to the track timeline. The CLI reports section labels and boundaries without confidence scores.

## Engine and checkpoints

Setup pins `edmformer.cpp` at `75d5fa7179af55f3bdc34a83b17626dd265f9fce` and ggml at `2d191b5dee1a591c41ee8a653ce42bfcd9c8716d`. It applies a patch to retain full native-rate logits from each audio window. The upstream CLI uses the SongFormer frame rate as a cap for both heads, which can shorten EDMFormer output on tracks longer than about 4:40. DJAI checks final coverage before saving a timeline. [Upstream engine](https://github.com/key2/edmformer.cpp)

The installer records source revisions and digests alongside the generated files in `weights/manifest.json`. It checks Hugging Face artifacts against the LFS SHA-256 or Git blob ID for the recorded revision, cross-checks the published MusicFM and SongFormer checksums, and checks the EDM-98 checkpoint against its pinned Git LFS SHA-256. The initial Hugging Face revision is resolved from each publisher’s repository and reused on retries. [Checkpoint provenance](https://github.com/key2/edmformer.cpp#models-provenance-and-gguf-conversion)

- MusicFM is MIT licensed. [MusicFM](https://huggingface.co/minzwon/MusicFM)
- MuQ weights use CC BY-NC 4.0, which permits noncommercial use. [MuQ weights](https://huggingface.co/OpenMuQ/MuQ-large-msd-iter)
- SongFormer weights use CC BY 4.0. [SongFormer weights](https://huggingface.co/ASLP-lab/SongFormer)
- EDMFormer uses the fine-tuned EDM-98 EMA checkpoint. [EDM-98 checkpoint repository](https://github.com/25ohms/EDM-98)

An existing compatible CLI can be configured through `local-models.json`. Required fields are `executable` and `models_dir`, using absolute paths or paths relative to the settings file. Optional fields include `version`, `timeout_seconds` (900 by default), `cpu_only`, and `prepare_pcm`. The managed setup enables `prepare_pcm` to decode supported files into a temporary 24 kHz mono WAV using DJAI’s FFmpeg. The temporary audio and model output are removed after processing.
