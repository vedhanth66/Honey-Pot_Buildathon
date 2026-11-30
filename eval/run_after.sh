#!/usr/bin/env bash
set -u
cd "$(dirname "$0")/.."
export PYTHONIOENCODING=utf-8 PYTHONUNBUFFERED=1
PY=.venv/Scripts/python
log() { echo "[$(date +%H:%M:%S)] $*"; }
log "test2 generation"; $PY -m eval.gen_corpus --split test2 --limit 3 > eval/logs/gen_test2.log 2>&1; tail -1 eval/logs/gen_test2.log
$PY -m eval.finalize_test2
log "detection (local, incl. test2)"; $PY -m eval.run_detection --skip-llm > eval/logs/detection_final.log 2>&1
# re-attach zero-shot predictions from cache (no new calls needed)
$PY -m eval.run_detection --zs-limit 3 > eval/logs/detection_final_zs.log 2>&1
$PY -m eval.export_appendix > /dev/null 2>&1; $PY -m eval.analyze > eval/logs/analyze.log 2>&1
log "AFTER DONE"
