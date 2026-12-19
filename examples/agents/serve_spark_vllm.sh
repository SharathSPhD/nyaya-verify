#!/usr/bin/env bash
# Serve an open-weight tool-calling model (Qwen3-14B, HF cache) with vLLM on the DGX Spark, OpenAI-compatible
# on 127.0.0.1:8130 (reach it from a laptop with: ssh -N -L 8130:127.0.0.1:8130 <spark>).
# Context: Qwen3-14B is 32K native; Hermes Agent refuses models under 64K, so YaRN (factor 2, the Qwen-documented
# method) extends it to 64K. Static YaRN can slightly affect short-text quality; the report states this.
# Thinking is switched off server-side (bf16 14B decodes ~8 tok/s on the GB10, so Qwen3's thinking mode makes one
# case take hours); the same setting applies to every framework. No API key, no paid service. Qwen3 emits Hermes-format tool calls, so vLLM's `hermes` parser is used.
set -euo pipefail
docker rm -f nyaya-live-qwen3 >/dev/null 2>&1 || true
docker run -d --name nyaya-live-qwen3 --gpus all --ipc=host -p 127.0.0.1:8130:8000 \
  -e HF_HOME=/hf -e HF_HUB_OFFLINE=1 -v "$HOME/.cache/huggingface:/hf:ro" \
  nvcr.io/nvidia/vllm:26.09-py3 \
  vllm serve Qwen/Qwen3-14B --served-model-name qwen3-14b --max-model-len 65536 \
  --hf-overrides '{"rope_scaling":{"rope_type":"yarn","factor":2.0,"original_max_position_embeddings":32768}}' \
  --gpu-memory-utilization 0.45 --enable-auto-tool-choice --tool-call-parser hermes \
  --default-chat-template-kwargs '{"enable_thinking": false}' --host 0.0.0.0 --port 8000
