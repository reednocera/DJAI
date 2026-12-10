#!/usr/bin/env bash
set -euo pipefail

USAGE='Usage: scripts/setup-local-models.sh [--data-dir DIRECTORY] [--replace-config]'
DATA_DIR="${DJAI_DATA_DIR:-$HOME/Library/Application Support/DJAI}"
REPLACE_CONFIG=0
while (($#)); do
  case "$1" in
    --data-dir)
      (($# >= 2)) || { echo "$USAGE" >&2; exit 2; }
      DATA_DIR="$2"
      shift 2
      ;;
    --replace-config)
      REPLACE_CONFIG=1
      shift
      ;;
    -h|--help)
      echo "$USAGE"
      exit 0
      ;;
    *)
      echo "$USAGE" >&2
      exit 2
      ;;
  esac
done

if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
  echo "This installer runs on Apple Silicon macOS. Use a native arm64 Terminal session." >&2
  exit 1
fi
if ! xcode-select -p >/dev/null 2>&1; then
  echo "Run xcode-select --install to add Apple's C++ tools, and then rerun this script." >&2
  exit 1
fi

# Finder-launched commands can inherit a PATH without Homebrew.
export PATH="/opt/homebrew/bin:$PATH"
if ! command -v cmake >/dev/null || ! command -v python3.12 >/dev/null; then
  if ! command -v brew >/dev/null; then
    echo "Install CMake and an arm64 Python 3.12, or use Homebrew: brew install cmake python@3.12" >&2
    exit 1
  fi
  packages=()
  command -v cmake >/dev/null || packages+=(cmake)
  command -v python3.12 >/dev/null || packages+=(python@3.12)
  brew install "${packages[@]}"
fi
python3.12 -c 'import platform, sys; sys.exit(platform.machine() != "arm64")' || {
  echo "Python 3.12 must be an arm64 build for the local conversion tools." >&2
  exit 1
}

ENGINE_REV=75d5fa7179af55f3bdc34a83b17626dd265f9fce
GGML_REV=2d191b5dee1a591c41ee8a653ce42bfcd9c8716d
ENGINE_BUILD=full-timeline-v1
DATA_DIR="$(python3.12 -c 'import sys; from pathlib import Path; print(Path(sys.argv[1]).expanduser().resolve())' "$DATA_DIR")"
INSTALL="$DATA_DIR/local-models/$ENGINE_REV-$GGML_REV-$ENGINE_BUILD"
ENGINE_SRC="$INSTALL/edmformer.cpp"
GGML_SRC="$INSTALL/ggml"
WEIGHTS="$INSTALL/weights"
CLI="$INSTALL/build/edmformer-cli"
CONVERTER="$INSTALL/conversion-venv/bin/python"

mkdir -p "$INSTALL" "$WEIGHTS"
LOCK="$DATA_DIR/local-models/.setup-lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "A model setup is already in progress. If an interrupted run left an empty lock, remove $LOCK and retry." >&2
  exit 1
fi
trap 'rmdir "$LOCK"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

checkout() {
  local repo="$1" revision="$2" destination="$3"
  if [[ ! -d "$destination/.git" ]]; then
    git init -q "$destination"
  fi
  if ! git -C "$destination" cat-file -e "$revision^{commit}" 2>/dev/null; then
    git -C "$destination" fetch -q --depth 1 "$repo" "$revision"
  fi
  git -C "$destination" checkout -q --detach "$revision"
}

if [[ ! -x "$CLI" ]]; then
  echo "Building the local Metal structure engine."
  checkout https://github.com/key2/edmformer.cpp.git "$ENGINE_REV" "$ENGINE_SRC"
  checkout https://github.com/ggml-org/ggml.git "$GGML_REV" "$GGML_SRC"

  # The supplied upstream head runs at 12.5 fps. Its fixed 8.333 fps
  # accumulation discards valid EDMFormer frames after about 280 seconds.
  # Windows have no overlap, so keep all native-rate logits in order.
  python3.12 - "$ENGINE_SRC" "$ENGINE_REV" <<'PY'
from pathlib import Path
import subprocess
import sys

source, revision = Path(sys.argv[1]), sys.argv[2]
path = "src/pipeline.cpp"
original = subprocess.check_output(["git", "-C", str(source), "show", f"{revision}:{path}"], text=True)
original = original[:original.index("// app.py accumulates")] + original[original.index("// concatenate feature-wise:"):]
begin = original.index("    const int64_t total_len")
end = original.index("    for (int64_t i = 0;", begin)
original = original[:begin] + "    song_logits out;\n\n" + original[end:]
begin = original.index("        const int64_t start =")
end = original.index("    return out;", begin)
patched = original[:begin] + """        if (T2 <= 0 || bnd.size() != (size_t) T2 ||
            fun.size() != (size_t) T2 * sf.num_classes) return {};
        out.boundary.insert(out.boundary.end(), bnd.begin(), bnd.end());
        out.function.insert(out.function.end(), fun.begin(), fun.end());
    }

""" + original[end:]
embedding_check = "        const int64_t L = std::min(std::min(T30, T30), std::min(T420m, T420q));"
if patched.count(embedding_check) != 1:
    raise RuntimeError("The pinned embedding-window code no longer matches its expected source.")
patched = patched.replace(embedding_check, embedding_check + "\n        if (L < sf.ds_kernel) continue;")
(source / path).write_text(patched)

path = "src/main.cpp"
original = subprocess.check_output(["git", "-C", str(source), "show", f"{revision}:{path}"], text=True)
fallback = "    if (!variant.empty() && sf.variant != variant) sf.set_variant(variant);  // fallback only"
if original.count(fallback) != 1:
    raise RuntimeError("The pinned CLI head selection no longer matches its expected source.")
patched = original.replace(fallback, """    if (!variant.empty() && sf.variant != variant) {
        fprintf(stderr, "requested head %s, found %s in the model weights\\n",
                variant.c_str(), sf.variant.c_str());
        return 1;
    }""")
(source / path).write_text(patched)
PY

  cmake -S "$ENGINE_SRC" -B "$INSTALL/build" \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_ARCHITECTURES=arm64 \
    -DEDMFORMER_GGML_DIR="$GGML_SRC" -DBUILD_SHARED_LIBS=OFF \
    -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON -DGGML_BLAS=ON -DGGML_OPENMP=OFF
  cmake --build "$INSTALL/build" --target edmformer-cli --parallel 4
fi

# The conversion environment is private to the installer. PyTorch is not
# loaded by DJAI or by the engine when analyzing a track.
if [[ ! -f "$INSTALL/conversion-venv/.dependencies-ok" ]]; then
  echo "Installing Python tools for one-time checkpoint conversion."
  python3.12 -m venv "$INSTALL/conversion-venv"
  "$CONVERTER" -m pip install --disable-pip-version-check \
    "torch==2.6.0" "torchaudio==2.6.0" "numpy==2.2.6" "safetensors==0.5.3" \
    "gguf==0.17.1" "huggingface_hub==0.35.3" "omegaconf==2.3.0"
  touch "$INSTALL/conversion-venv/.dependencies-ok"
fi

"$CONVERTER" - "$INSTALL" "$ENGINE_REV" "$GGML_REV" "$ENGINE_BUILD" "$REPLACE_CONFIG" <<'PY'
from hashlib import file_digest, sha1
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
import json
import os
import re
import shutil
import subprocess
import sys
import wave

from huggingface_hub import HfApi, hf_hub_download

install = Path(sys.argv[1])
engine_rev, ggml_rev, build_id, replace_config = sys.argv[2:]
cli = install / "build" / "edmformer-cli"
weights = install / "weights"
source_dir = install / "checkpoints"
checkpoints = source_dir / "src" / "SongFormer" / "ckpts"
checkpoints.mkdir(parents=True, exist_ok=True)
version = f"edmformer.cpp:{engine_rev}:ggml:{ggml_rev}:{build_id}"
manifest_path = weights / "manifest.json"
repos_path = source_dir / "revisions.json"
model_names = ("musicfm-f16.gguf", "muq-f16.gguf", "songformer-f32.gguf", "edmformer-f32.gguf")


def atomic_json(path, value):
    output = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(output.name)
    try:
        with output:
            json.dump(value, output, indent=2)
            output.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def digest(path, algorithm="sha256"):
    with path.open("rb") as incoming:
        return file_digest(incoming, algorithm).hexdigest()


def gguf_matches(path, expected):
    if not path.is_file():
        return False
    with path.open("rb") as model:
        return model.read(4) == b"GGUF" and digest(path) == expected


try:
    manifest = json.loads(manifest_path.read_text())
    ready = manifest["version"] == version and all(
        gguf_matches(weights / name, manifest["weights_sha256"][name]) for name in model_names
    )
except (OSError, ValueError, KeyError, TypeError):
    ready = False

if not ready:
    api = HfApi(endpoint="https://huggingface.co")
    try:
        revisions = json.loads(repos_path.read_text())
    except FileNotFoundError:
        revisions = {}
    edm_digest = "1412e207645e9a71adc09777714dd251ce7805cada9bf19518d2e455a977e165"
    source_hashes = {}

    def hf_files(repo, outputs):
        # Resolve a public source to an immutable snapshot once, including on
        # retries. LFS SHA-256 or Git blob IDs come from that exact snapshot.
        info = api.model_info(repo, revision=revisions.get(repo), files_metadata=True, token=False)
        if not isinstance(info.sha, str) or not re.fullmatch(r"[0-9a-f]{40}", info.sha):
            raise RuntimeError(f"No immutable checkpoint revision returned for {repo}.")
        revisions[repo] = info.sha
        atomic_json(repos_path, revisions)
        siblings = {entry.rfilename: entry for entry in info.siblings}
        for name, (target, original_md5) in outputs.items():
            metadata = siblings[name]
            target.parent.mkdir(parents=True, exist_ok=True)
            incoming = Path(hf_hub_download(
                repo, name, revision=info.sha, local_dir=target.parent,
                token=False, endpoint="https://huggingface.co",
            ))
            if metadata.lfs is not None:
                actual = digest(incoming)
                verified = actual == metadata.lfs.sha256 and incoming.stat().st_size == metadata.lfs.size
            else:
                if metadata.size is None or metadata.size > 10_000_000:
                    raise RuntimeError(f"No LFS checksum was published for {repo}/{name}.")
                data = incoming.read_bytes()
                blob = sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
                verified = blob == metadata.blob_id
                actual = digest(incoming)
            if not verified or (original_md5 and digest(incoming, "md5") != original_md5):
                incoming.unlink()
                raise RuntimeError(f"Checksum mismatch for {repo}/{name}. The bad download was removed.")
            if incoming != target:
                shutil.copyfile(incoming, target)
            source_hashes[f"{repo}/{name}"] = actual

    print("Downloading and verifying the original model checkpoints.", flush=True)
    hf_files("minzwon/MusicFM", {
        "pretrained_msd.pt": (checkpoints / "MusicFM" / "pretrained_msd.pt", "df930aceac8209818556c4a656a0714c"),
        "msd_stats.json": (checkpoints / "MusicFM" / "msd_stats.json", "75ab2e47b093e07378f7f703bdb82c14"),
    })
    hf_files("OpenMuQ/MuQ-large-msd-iter", {
        "model.safetensors": (checkpoints / "MuQ" / "model.safetensors", None),
        "config.json": (checkpoints / "MuQ" / "config.json", None),
    })
    hf_files("ASLP-lab/SongFormer", {
        "SongFormer.safetensors": (checkpoints / "SongFormer.safetensors", "5a24800e12ab357744f8b47e523ba3e6"),
    })

    edm_revision = "2dd942f2f9e71ffd826346828eeaba1dd3ece56a"
    edm_checkpoint = checkpoints / "edm98-model.pt"
    if not edm_checkpoint.exists() or digest(edm_checkpoint) != edm_digest:
        incoming = edm_checkpoint.with_suffix(".download")
        subprocess.run([
            "curl", "--fail", "--location", "--retry", "3", "--connect-timeout", "20",
            "--output", str(incoming),
            f"https://media.githubusercontent.com/media/25ohms/EDM-98/{edm_revision}/data/checkpoints/model.pt",
        ], check=True)
        if digest(incoming) != edm_digest:
            incoming.unlink()
            raise RuntimeError("Checksum mismatch for the EDM-98 checkpoint. The bad download was removed.")
        incoming.replace(edm_checkpoint)
    source_hashes["25ohms/EDM-98/data/checkpoints/model.pt"] = edm_digest
    revisions["25ohms/EDM-98"] = edm_revision

    converters = install / "edmformer.cpp" / "convert"
    original = (converters / "convert_ssl.py").read_text()
    cache_literal = "~/.cache/huggingface/hub/models--OpenMuQ--MuQ-large-msd-iter/snapshots/*/model.safetensors"
    if original.count(cache_literal) != 1:
        raise RuntimeError("The pinned MuQ converter no longer matches its expected source.")
    # Route MuQ through the private verified download instead of the shared Hugging Face cache.
    ssl_converter = source_dir / "convert_ssl.py"
    ssl_converter.write_text(original.replace(cache_literal, "src/SongFormer/ckpts/MuQ/model.safetensors"))
    conversions = {
        "musicfm-f16.gguf": (ssl_converter, "--model", "musicfm"),
        "muq-f16.gguf": (ssl_converter, "--model", "muq"),
        "songformer-f32.gguf": (converters / "convert_songformer.py", "--variant", "songformer"),
        "edmformer-f32.gguf": (
            converters / "convert_songformer.py", "--ckpt", edm_checkpoint, "--variant", "edmformer",
            "--dataset", "EDMFormer",
        ),
    }
    print("Converting the verified checkpoints to local GGUF files.", flush=True)
    gguf_hashes = {}
    for name, command in conversions.items():
        target = weights / name
        pending = target.with_suffix(".pending.gguf")
        pending.unlink(missing_ok=True)
        subprocess.run([sys.executable, *command, "--out", pending], cwd=source_dir, check=True)
        with pending.open("rb") as model:
            if model.read(4) != b"GGUF":
                raise RuntimeError(f"Conversion did not produce a GGUF file for {name}.")
        gguf_hashes[name] = digest(pending)
        pending.replace(target)
    atomic_json(manifest_path, {
        "version": version, "source_revisions": revisions,
        "source_sha256": source_hashes, "weights_sha256": gguf_hashes,
    })

# Verify both explicit heads through the built CLI before publishing settings.
print("Checking both local structure models.", flush=True)
with TemporaryDirectory(prefix="djai-model-smoke-") as temporary:
    directory = Path(temporary)
    audio = directory / "test.wav"
    with wave.open(str(audio), "wb") as recording:
        recording.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        recording.writeframes(b"\0\0" * 24000 * 3)
    for mode, labels in (
        ("songformer", {"intro", "verse", "chorus", "bridge", "inst", "outro", "silence", "pre-chorus"}),
        ("edmformer", {"intro", "buildup", "drop", "breakdown", "outro", "silence"}),
    ):
        prefix = directory / mode
        completed = subprocess.run(
            [cli, "-m", weights, "-V", mode, "-o", prefix, "-q", audio],
            text=True, capture_output=True, timeout=180,
        )
        if completed.returncode:
            raise RuntimeError(f"{mode} exited with status {completed.returncode}.\n{completed.stderr[-4000:]}")
        sections = json.loads(prefix.with_suffix(".json").read_text())
        if (
            not sections or any(row["label"] not in labels for row in sections)
            or abs(sections[-1]["end"] - 3.0) > 0.25
            or f"variant {mode} (" not in completed.stderr
            or "weights are the other head's" in completed.stderr
        ):
            raise RuntimeError(f"The {mode} smoke check returned invalid output.")
        compute = next((line for line in reversed(completed.stderr.splitlines()) if line.startswith("compute: ")), "")
        print(f"{mode}: {compute.removeprefix('compute: ')}")

data_dir = install.parent.parent
config = data_dir / "local-models.json"
if os.path.lexists(config) and replace_config == "0":
    print(f"Kept the existing local model settings at {config}.")
    print("Use --replace-config to switch DJAI to this managed installation.")
else:
    atomic_json(config, {
        "executable": str(cli), "models_dir": str(weights), "version": version, "prepare_pcm": True,
    })
    print(f"Local models are ready. Settings: {config}")
PY
