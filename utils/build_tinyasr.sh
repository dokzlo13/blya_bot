#!/bin/sh
# Build the CPU library and install its source and verified models together.
set -eu

readonly TINYASR_COMMIT=39021c5372df3d311c9968583c60331e03ab097b
readonly SILERO_COMMIT=446da2ad95fc90d67a3b12e12ea3f5410b9b3ec4
readonly TINYASR_SHA256=78ab8bfdf294829dcc804ec9403283bb9ce4e69483ea59812c49ea5934b7ee69
readonly SILERO_SHA256=f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31
readonly SILERO_LICENSE_SHA256=2e63e9a38b6e8fc0c7bc37ce174caca1862870856c6daf5697cfb785e925520b

if [ "$#" -ne 1 ] || [ -z "$1" ]; then
    echo "Usage: $0 OUTPUT_DIRECTORY" >&2
    exit 2
fi

output=$1
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

(
    cd "$work"
    # Avoid downloading the full collection of language models.
    git init --quiet
    git remote add origin https://github.com/dkaraush/tinyasr.git
    git fetch --depth=1 --filter=blob:none origin "$TINYASR_COMMIT"
    git checkout "$TINYASR_COMMIT" -- Cargo.toml src include LICENSE models/en-ru-uk.tzf.gz
    gzip -dc models/en-ru-uk.tzf.gz > en-ru-uk.tzf

    silero_url="https://raw.githubusercontent.com/snakers4/silero-vad/$SILERO_COMMIT"
    curl -fsSL --retry 3 "$silero_url/src/silero_vad/data/silero_vad.onnx" -o silero_vad.onnx
    curl -fsSL --retry 3 "$silero_url/LICENSE" -o SILERO-VAD-LICENSE
    sha256sum --check <<SHA256
$TINYASR_SHA256  en-ru-uk.tzf
$SILERO_SHA256  silero_vad.onnx
$SILERO_LICENSE_SHA256  SILERO-VAD-LICENSE
SHA256

    CARGO_TARGET_DIR=target cargo rustc --release --offline --features c-api --lib --crate-type cdylib
)

mkdir -p "$output/src"
install -m 644 "$work/target/release/libtinyasr.so" "$work/en-ru-uk.tzf" "$work/silero_vad.onnx" "$output/"
cp -R "$work/Cargo.toml" "$work/src" "$work/include" "$work/LICENSE" "$output/src/"
install -m 755 "$0" "$output/src/build_tinyasr.sh"
install -m 644 "$work/SILERO-VAD-LICENSE" "$output/src/"
