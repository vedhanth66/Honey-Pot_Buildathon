#!/usr/bin/env bash
# Sequential run of all LLM-dependent experiments (shared, rate-limited API quota).
set -u
cd "$(dirname "$0")/.."
export PYTHONIOENCODING=utf-8 PYTHONUNBUFFERED=1
PY=.venv/Scripts/python
log() { echo "[$(date +%H:%M:%S)] $*"; }
log "ALOBS";            $PY -m eval.alobs --limit 3            > eval/logs/alobs_run.log 2>&1;   tail -1 eval/logs/alobs_run.log
log "label audit";      $PY -m eval.label_audit                > eval/logs/label_audit.log 2>&1; tail -3 eval/logs/label_audit.log
log "multilingual";     $PY -m eval.build_multilingual         > eval/logs/multilingual.log 2>&1; tail -1 eval/logs/multilingual.log
log "detection+LLM";    $PY -m eval.run_detection --zs-limit 3 > eval/logs/detection.log 2>&1;   tail -1 eval/logs/detection.log
log "injection repair"; $PY -m eval.injection_eval --repair    > eval/logs/injection_repair.log 2>&1; tail -2 eval/logs/injection_repair.log
log "judge";            $PY -m eval.judge                      > eval/logs/judge.log 2>&1;       tail -4 eval/logs/judge.log
log "appendix+analyze"; $PY -m eval.export_appendix > /dev/null 2>&1; $PY -m eval.analyze > eval/logs/analyze.log 2>&1
log "ALL DONE"
