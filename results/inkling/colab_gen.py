#!/usr/bin/env python3
"""Runs on the Colab VM (PLAN.md deviation 38). Sends each prompt once to the local llama-server and saves the whole reply.

  python3 colab_gen.py PROMPTS.json OUTDIR MAX_TOKENS

PROMPTS.json is [{"id": ..., "prompt": ...}]. No grading here: replies are downloaded and graded on the host with the
harness extractor (bench/grade_all.py extract) and the frozen grader. Resumable: an id with a saved reply is skipped."""
import datetime, json, os, sys, time, urllib.request

URL = "http://127.0.0.1:8123/v1/chat/completions"
prompts, out, cap = json.load(open(sys.argv[1])), sys.argv[2], int(sys.argv[3])
os.makedirs(out, exist_ok=True)
for it in prompts:
    fp = os.path.join(out, it["id"] + ".json")
    if os.path.exists(fp): continue
    # Sampling is the 2026-11-22 setting (results/inkling/SETTINGS_NOTES.md); no reasoning_effort is sent, so the template default applies.
    req = {"messages": [{"role": "user", "content": it["prompt"]}], "max_tokens": cap, "temperature": 1.0, "top_k": 50, "top_p": 1.0, "min_p": 0, "stream": False}
    t0 = time.monotonic(); err = None; resp = {}
    try:
        resp = json.load(urllib.request.urlopen(urllib.request.Request(URL, json.dumps(req).encode(), {"Content-Type": "application/json"}), timeout=4 * 3600))
    except Exception as e:
        err = repr(e)[:300]
    wall = time.monotonic() - t0
    ch = (resp.get("choices") or [{}])[0]; msg = ch.get("message") or {}; us = resp.get("usage") or {}; tm = resp.get("timings") or {}
    row = {"id": it["id"], "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "max_tokens": cap, "wall_s": round(wall, 2),
           "finish_reason": ch.get("finish_reason"), "in_tok": us.get("prompt_tokens"), "out_tok": us.get("completion_tokens"),
           "gen_tps": tm.get("predicted_per_second"), "error": err, "content": msg.get("content") or "", "reasoning": msg.get("reasoning_content") or ""}
    json.dump(row, open(fp + ".tmp", "w")); os.replace(fp + ".tmp", fp)
    print(it["id"], row["finish_reason"], row["out_tok"], round(wall), round(row["gen_tps"] or 0, 1), err or "", flush=True)
print("DONE", flush=True)
