#!/usr/bin/env bash
# Qwen3.5 4B'yi llama.cpp sunucusuyla başlatır (127.0.0.1:8080). Derlenmiş program ve model önbellekte tutulur.
set -euo pipefail
K="$HOME/.cache/zeka"; mkdir -p "$K"
S="$K/llama/llama-server"
if [ ! -x "$S" ]; then
  echo "llama.cpp derleniyor (bir kez, ~5 dk)…"
  rm -rf /tmp/llsrc /tmp/llb
  git clone -q --depth 1 https://github.com/ggml-org/llama.cpp /tmp/llsrc
  cmake -S /tmp/llsrc -B /tmp/llb -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DGGML_NATIVE=OFF \
    -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DBUILD_SHARED_LIBS=OFF \
    -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF >/dev/null
  cmake --build /tmp/llb -j"$(nproc)" --target llama-server >/dev/null
  mkdir -p "$K/llama"; cp /tmp/llb/bin/llama-server "$S"
fi
M="$K/qwen3.5-4b-q4_k_m.gguf"
if [ ! -s "$M" ]; then
  echo "Qwen3.5 4B indiriliyor (~3 GB)…"
  curl -sSfL --retry 5 -o "$M.part" "https://huggingface.co/bartowski/Qwen_Qwen3.5-4B-GGUF/resolve/main/Qwen_Qwen3.5-4B-Q4_K_M.gguf"
  mv "$M.part" "$M"
fi
nohup "$S" -m "$M" -c 16384 -t "$(nproc)" --jinja --reasoning-budget 0 --host 127.0.0.1 --port 8080 > /tmp/llama.log 2>&1 &
for i in $(seq 240); do
  if curl -sf 127.0.0.1:8080/health >/dev/null; then echo "Qwen hazır"; exit 0; fi
  sleep 2
done
tail -40 /tmp/llama.log; exit 1
