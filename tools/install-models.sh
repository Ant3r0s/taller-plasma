#!/usr/bin/env bash
set -euo pipefail

data="$HOME/.local/share/taller-modelos"
mkdir -p "$data/models" "$data/voices"
install_asset() {
    local url="$1" digest="$2" target="$3"
    if [[ -f "$target" ]] && printf '%s  %s\n' "$digest" "$target" | sha256sum --check --status; then
        return
    fi
    if [[ -e "$target" ]]; then
        printf 'Ya existe %s con otro contenido.\n' "$target" >&2
        return 1
    fi
    curl -fL --retry 3 -C - "$url" -o "$target.part"
    printf '%s  %s\n' "$digest" "$target.part" | sha256sum --check
    mv -- "$target.part" "$target"
}

install_asset https://huggingface.co/ggml-org/gemma-4-E2B-it-GGUF/resolve/2a8538c/gemma-4-E2B-it-Q4_0.gguf \
    8e30dff3ac4c8434c49a7036fa15564bdbb6044e42bf04550bf1a096ad7e6a52 "$data/models/gemma-4-E2B-it-Q4_0.gguf"
install_asset https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin \
    1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b "$data/models/ggml-small.bin"
voices=https://huggingface.co/rhasspy/piper-voices/resolve/1f265c6bbb3612a8581fc384c91b23fe0b5a0297/es/es_ES/sharvard/medium
install_asset "$voices/es_ES-sharvard-medium.onnx" \
    40febfb1679c69a4505ff311dc136e121e3419a13a290ef264fdf43ddedd0fb1 "$data/voices/es_ES-sharvard-medium.onnx"
install_asset "$voices/es_ES-sharvard-medium.onnx.json" \
    7438c9b699c72b0c3388dae1b68d3f364dc66a2150fe554a1c11f03372957b2c "$data/voices/es_ES-sharvard-medium.onnx.json"

python -m venv "$data/venv"
"$data/venv/bin/python" -m pip install 'piper-tts==1.8.0'
