#!/bin/sh
# Build the CPU library and install its source and verified models together.
set -eu

if [ "$#" -ne 1 ] || [ -z "$1" ]; then
    echo "Usage: $0 OUTPUT_DIRECTORY" >&2
    exit 2
fi

output=$1
revision=39021c5372df3d311c9968583c60331e03ab097b
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

(
    cd "$work"
    # Fetch only the files for the C API and the two models we ship.
    git init --quiet
    git remote add origin https://github.com/dkaraush/tinyasr.git
    git fetch --depth=1 --filter=blob:none origin "$revision"
    git checkout "$revision" -- Cargo.toml src include LICENSE \
        models/en-ru-uk.tzf.gz models/silero_vad.onnx.gz

    gzip -dc models/en-ru-uk.tzf.gz > en-ru-uk.tzf
    gzip -dc models/silero_vad.onnx.gz > silero_vad.onnx
    sha256sum --check <<'SHA256'
78ab8bfdf294829dcc804ec9403283bb9ce4e69483ea59812c49ea5934b7ee69  en-ru-uk.tzf
f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31  silero_vad.onnx
SHA256

    CARGO_TARGET_DIR=target cargo rustc --release --offline --features c-api --lib --crate-type cdylib
)

mkdir -p "$output/src"
install -m 644 "$work/target/release/libtinyasr.so" "$work/en-ru-uk.tzf" "$work/silero_vad.onnx" "$output/"
cp -R "$work/Cargo.toml" "$work/src" "$work/include" "$work/LICENSE" "$output/src/"
install -m 755 "$0" "$output/src/build_tinyasr.sh"
