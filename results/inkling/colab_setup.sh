#!/bin/bash
# Runs on the Colab VM (PLAN.md deviation 38): fetch llama.cpp b12600 (CUDA) and the GGUF, start llama-server at the context given.
#   bash colab_setup.sh 65536 [extra llama-server arguments, e.g. -ub 128]
# Run it under nohup and poll setup.log; "READY" or "FAILED" is the last line.
CTX="${1:-65536}"; shift
A=/content/inkling
mkdir -p "$A" && cd "$A" || exit 1
B=https://github.com/ggml-org/llama.cpp/releases/download/b12600
if [ ! -x "$A/llama-b12600/llama-server" ]; then
  wget -q "$B/llama-b12600-bin-ubuntu-cuda-12.8-x64.tar.gz" -O l.tgz && tar -xzf l.tgz
  D=$(dirname "$(find "$A" -name llama-server -type f | head -1)")
  [ "$D" != "$A/llama-b12600" ] && mv "$D" "$A/llama-b12600"
  # without the CUDA runtime beside the binary the server silently runs on the CPU
  wget -q "$B/cudart-llama-b12600-bin-ubuntu-cuda-12.8-x64.tar.gz" -O c.tgz && tar -xzf c.tgz -C "$A/llama-b12600" --strip-components=1
fi
[ -s m.gguf ] || wget -q https://huggingface.co/ggml-org/Inkling-2-Mini-GGUF/resolve/main/Inkling-2-Mini-IQ4_NL.gguf -O m.gguf
echo "gguf bytes $(stat -c %s m.gguf)"
LD_LIBRARY_PATH="$A/llama-b12600:/usr/lib64-nvidia" nohup "$A/llama-b12600/llama-server" -m m.gguf --jinja -c "$CTX" -t 6 -tb 6 -np 1 -ngl 99 \
  --temp 1.0 --top-k 50 --top-p 1.0 --min-p 0 --port 8123 --host 127.0.0.1 "$@" > "server-$CTX.log" 2>&1 < /dev/null &
echo "server pid $!"
for _ in $(seq 1 300); do
  if curl -sf http://127.0.0.1:8123/health > /dev/null; then
    nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader
    grep -i -E "n_ctx|kv|buffer size|offloaded" "server-$CTX.log" | cut -c1-200 | head -12
    echo "READY ctx=$CTX $*"; exit 0
  fi
  kill -0 $! 2>/dev/null || { grep -i -E "out of memory|failed" "server-$CTX.log" | head -4; echo "FAILED server exited ctx=$CTX $*"; exit 1; }
  sleep 2
done
echo "FAILED no health after 600 s"; exit 1
