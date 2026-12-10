#!/usr/bin/env bash
# Runs the 16-scenario agent suite per model/config on a separate DB, records Ollama RAM per model.
cd "$(dirname "$0")/.."
export KIRANA_DB=bench.db KIRANA_BILLS=bench_bills
mkdir -p benchmarks/agent
run() { # model grounding tag
  LLM_MODEL=$1 GROUNDING=$2 BENCH_TAG=$3 uv run python -X utf8 tests/tests_agent.py > "benchmarks/agent/log_${1//:/_}$3.txt" 2>&1
  curl -s http://localhost:11434/api/ps > "benchmarks/agent/ps_${1//:/_}$3.json"
  grep -E "^SUMMARY" "benchmarks/agent/log_${1//:/_}$3.txt"
}
run qwen3:1.7b 1 _g_run1
run qwen3:1.7b 1 _g_run2
run qwen3:1.7b 1 _g_run3
run qwen3:1.7b 0 _nog
run qwen3:4b-instruct-2507-q4_K_M 1 _g
run qwen3:8b 1 _g
