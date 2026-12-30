# 05: Model servers: fit and throughput tests

**What to build:** Real runs that settle the server setup: whether GLM fits on 2 B200s or needs 4, which GPU type Qwen runs on (an RTX Pro 6000 in its own job, or a B200 next to GLM), which vLLM build the driver needs, and first throughput numbers at several requests at once. The server job, its smoke test and the throughput check exist and were tested against fakes.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] The vLLM images are imported (job 3429441, done).
- [x] The Qwen test on an RTX Pro 6000 passes the smoke test (job 3429822, 2026-11-20; see Comments).
- [x] GLM starts on B200s: the hang in job 3429442 (while vLLM linked the GPUs) is found and worked around (`glm-check.sh`). Job 3430471: try a2 works (see Comments).
- [x] The GLM test on 2 B200s has run: it fits or it doesn't; KV cache size and maximum concurrency are recorded. 16 trials at once need about 2M tokens; the estimate for 2 B200s is about 1M, if it fits at all. Job 3430471: it fits, but with 658,902 tokens (2.51×).
- [x] GLM test on 4 RTX Pro 6000s on one node (job 3429843): **doesn't fit**, −1.54 GiB left for the KV cache (see Comments).
- [x] The 4-bit GLM (`nvidia/GLM-5.3-Flash-NVFP4`, 190 GiB, `GLM_VARIANT=nvfp4`) is downloaded and tested on 4 RTX Pro 6000s: it fits or it doesn't; KV cache size, smoke test, throughput. It fits (3,390,959 tokens), but its output is noise (jobs 3432541, 3437570).
- [x] The 4-bit and 8-bit GLM are compared on the same 2 B200s (`glm-check.sh`, try `n`): KV cache size and throughput side by side. Job 3430471; the table is in `technical-notes.md`.
- [x] With vLLM 0.32.0, the 4-bit GLM on 4 RTX Pro 6000s **fails** the checks in `decisions.md` ("Choosing the frontier model"): its output is noise with the default expert kernel (job 3432541) and with Marlin for the experts and for all 4-bit layers (job 3437570).
- [x] Retried with vLLM 0.34.0 (`glm-rtx-check.sh`, job 3438345): **it answers correctly**, smoke test all PASS, KV cache 3,830,684 tokens. The RTX route is open again.
- [x] Both servers in one job on one RTX node, 4+1 GPUs, both on vLLM 0.34.0: both smoke tests ALL PASS (job 3440367).
- [x] The 8-bit GLM on 8 RTX Pro 6000s (a whole node): **hung at startup** in NCCL's setup (job 3438346).
- [x] The other two checks for the 4-bit GLM on 4 RTX Pro 6000s: one OpenCode session with at least 20 tool calls, all arriving as tool calls, and clean output over that session. **Both pass** in two B trials on GLM (ticket 09; jobs 3440718 and 3440823): 174 and 144 tool calls, no tool-call markup in the text, clean output.
- [x] ~~If GLM fits on neither, it's tested on 4 B200s.~~ Dropped: the B200s are no longer available to you (2026-11-22).
- [x] You choose the frontier model (version and GPUs) by the evening of 2026-11-24. If no candidate passes by then, DeepSeek-V4-Flash-0731 is downloaded and tested. **Chosen 2026-11-23:** the 4-bit GLM on 4 RTX Pro 6000s, Qwen on a fifth GPU of the same node, vLLM 0.34.0.
- [x] Recorded in `decisions.md` ("Setup"): GLM's GPUs, Qwen's GPU type, one server job or two, the driver and image, and the sampling values (each model's own `generation_config.json`; you confirmed them on 2026-11-24, `decisions.md` "Constants"). `serve.sh` now serves the 4-bit GLM by default.

**Read first:**

- The server scripts and their README in `cluster/serve/`
- `decisions.md`: "Setup", "Constants" (sampling)

## Comments

**2026-11-20, Qwen test, job 3429683** (gx32, RTX Pro 6000 Blackwell Server Edition, driver 590.48.01, CUDA 13 build):
- Startup about 4.5 min: unpack 30 s, weights 23 s (33.3 GiB), compile and graph capture about 3 min.
- KV cache 2,401,444 tokens; maximum concurrency 9.16× at 262,144 tokens per request.
- Attention block size 1056 tokens ("to ensure that attention page size is >= mamba page size"), Mamba cache mode `align`: prefix caching works in whole blocks only.
- Our sampling override is active (vLLM's log lists temperature 1.0, top_p 0.95, top_k 20, min_p 0, presence_penalty 0, repetition_penalty 1.0).
- Smoke test: all PASS except prefix caching (0 of 332 cached: the prompt was shorter than one block). Check now uses a ~7.8k-token prompt.
- Throughput, 16k-token prompts, 1024 output tokens, tokens/s per request (total): 1 at once 187 (175); 4: 127 (423); 8: 92 (610); 16: 64 (840). Time to first token 0.4 s at 1, 3.2 s at 16.
- Earlier attempt, job 3429443: vLLM's lookup by name and revision failed offline (the image's huggingface_hub 2.2.0 vs our 2.4.0 download); fixed by serving the snapshot folder (`technical-notes.md`).

**2026-11-20, Qwen test rerun, job 3429822** (same node and setup): smoke test ALL PASS. Prefix caching: 10,560 of 11,136 prompt tokens cached on a repeat, exactly 10 blocks of 1056. Startup about 3.5 min (unpack 85 s, weights 16 s, engine init 81 s). Throughput the same as job 3429683 within 2% (tokens/s per request: 186, 126, 92, 65 at 1, 4, 8, 16 at once), so the check is reproducible.

**2026-11-20, GLM test on 4 RTX Pro 6000s, job 3429843** (gx32, driver 590.48.01, CUDA 13 build, `fp8_ds_mla`, TP 4, GPU util 0.95): started 17:52, much earlier than estimated. GLM crashed during startup after about 4 minutes ("Engine core initialization failed"). The cause is further up in `serve/3429843/glm.log`, not in the job output. To be read.

**2026-11-20, GLM test on 2 B200s, job 3429442** (gx24, same driver and image, `fp8`, TP 2, GPU util 0.95): started 18:07 and didn't answer within the job's 1 h limit, so Slurm cancelled it at 19:07. The job output shows nothing past "starting", because vLLM's output went only to `serve/3429442/glm.log`. To be read: how far it got (weights, compile, graph capture, or a hang).

`serve.sh` now puts the cause in the job output itself:
- a status line every 5 minutes while a server starts;
- on a crash, vLLM's error lines;
- on a time-limit stop, the last log lines, printed first, before Slurm's kill about 30 s later.
Tested against fakes (crash, hang plus TERM, normal start).

**2026-11-20, logs read** (`context/evidence/serve/`):
- **RTX, job 3429843:**
  - GLM loaded fine: 78.47 GiB of weights per GPU, in 134 s.
  - CUDA graphs took 4.76 GiB; the rest about 9 GiB.
  - At GPU memory share 0.95 that left −1.54 GiB for the KV cache: "No available memory for the cache blocks".
  - 4 RTX Pro 6000s are out. 8 (a whole node) would fit, but without NVLink.
- **B200, job 3429442:**
  - The log stops at 18:08:59, 50 s after the start, on "vLLM is using nccl==2.30.7". So GLM hung while linking the two GPUs; it wasn't slow loading.
  - What hangs is one of: the CPU-side handshake, NCCL's own setup, or one of vLLM's NVLink-only all-reduce paths (`technical-notes.md`).
- **Next: `glm-check.sh` on 2 B200s.**
  - Up to four tries, each with one more workaround, and a stack dump when stuck.
  - If GLM gets past the hang and is short of memory, a retry at 0.97 with 16k prefill chunks.
  - Estimate for 2 B200s from the RTX numbers: weights ~157 GiB per GPU of ~174 GiB usable, leaving maybe 5–9 GiB, about 1M tokens of KV cache.
  - The hang fix applies to 4 B200s too.

**2026-11-20 ~22:00, queue check for `glm-check.sh`** (`sbatch --test-only`): earliest start 2026-11-21 23:16, the same for 2 and 4 B200s and for 1:00 and 1:30 limits. All 8 B200s are busy, and for about a week 2 at a time is realistic (`cluster.md`, "B200 queue"). Plan: submit with 2 GPUs, which has more chances to start early when single jobs end.

**2026-11-20, the 4-bit GLM as an option next to the 8-bit one** (your call: test both). B200s are rare (`cluster.md`, "B200 queue"). The 8-bit GLM doesn't fit on 4 RTX Pro 6000s.
- **The checkpoint:** `nvidia/GLM-5.3-Flash-NVFP4` (190 GiB, MIT) stores the 288 routed experts in NVFP4; attention and shared experts stay at higher precision. NVIDIA's table shows it level with BF16, including Terminal Bench 2.1 (82.0 vs 82.6) (`technical-notes.md`).
- **Same text in, same sampling:**
  - its tokenizer is byte-identical to the 8-bit one;
  - its chat template is an older copy of zai-org's, without the fix for `content: null`, so `serve.sh` gives it the official template from the FP8 snapshot;
  - its sampling defaults are the same (temperature 1.0, top_p 0.95).
- **How it's served:** under its own name, so every log and address file says which version ran.
- **Next:**
  - download it (CPU job);
  - test it on 4 RTX Pro 6000s;
  - `glm-check.sh` runs it on the B200s right after the 8-bit model, with the same settings.
- **If the 4-bit version becomes the frontier,** that's a change to `decisions.md` ("Frontier"), stated in the thesis.

**2026-11-20, 4-bit GLM downloaded** (job 3430609, cx04): `nvidia/GLM-5.3-Flash-NVFP4` @ `1d00738646cbb0c6d0a9eb403dac5f366f1473a7`, 191 GiB. The download took 5 min and the checksum check 9 min; all 44 files match. The RTX test (job 3430610) is expected to start 2026-11-21 00:15 on gx35. A first attempt (job 3430584) ran the old script, because the rsync hadn't happened yet; it was cancelled.

**2026-11-21, 4-bit GLM on 4 RTX Pro 6000s, job 3430610** (gx35, started 2026-11-20 23:38, earlier than estimated):
- **What happened:** the model loaded. Then vLLM's FlashInfer autotune (benchmarking kernel variants for the 4-bit experts) ran for about 30 minutes; meanwhile the log only repeated "No available shared memory broadcast block found in 60 seconds". At 00:13 a GPU process raised an exception inside the autotune dummy runs (`kernel_warmup.py:493`, `flashinfer_autotune`).
- **Not yet known:** the exception message itself, because `serve.sh`'s summary was cut off before it. The summary now shows the messages first.
- **Next:** read `serve/3430610/glm.log`, and rerun with `--no-enable-flashinfer-autotune`. That flag exists in vLLM 0.32.0 (`config/kernel.py`, `enable_flashinfer_autotune`), and Red Hat's recipe for its NVFP4 GLM uses it.
- **Even if the autotune works,** 30 minutes at every server start is too long, unless its cache file is kept on the share instead of in node RAM.

**2026-11-21, job 3430610 log read:**
- **It fits:** 47.63 GiB of weights per GPU (loaded in 67 s), KV cache 3,390,959 tokens (12.94× at 262k).
- **Why it crashed:** FlashInfer's autotune ran for 30 minutes over 23 batch sizes up to 32,768 tokens, then ran out of memory (4.11 GiB needed, 3.22 GiB free), because the KV cache was already allocated.
- **Fix:** `serve.sh` now turns GLM's autotune off by default (`GLM_AUTOTUNE=0`). That also covers both versions on the B200s, so they stay comparable.
- **For ticket 13:** maybe tune once with headroom and keep the cache file on the share.

**2026-11-21, 4-bit GLM on 4 RTX Pro 6000s without autotune, job 3432541** (gx33, 17:40–17:55):
- **Starts and fits:** answering after 4 min; KV cache 3,390,959 tokens (12.94× at 262k), as in job 3430610.
- **But the output is noise:** both tool-call requests ran to the 8,192-token limit, all of it "reasoning", without a tool call. The reasoning was exactly one character per token (English text: about four), with no error anywhere. Other users report this pattern on this GPU family with vLLM's kernels for the 4-bit experts; Marlin fixes it (`technical-notes.md`).
- Speed (not meaningful while the output is noise): tokens/s per request 96, 80, 64, 43 at 1, 4, 8, 16 at once.
- **Changed:**
  - `smoke_test.py` first asks "What is 17 + 25?" and prints the start of the reasoning and the answer;
  - if the answer is wrong, the other checks are skipped, and `serve.sh` stops with exit code 4: no throughput check, no address file. This also protects the study;
  - `glm-check.sh` reports this case for the B200s.
- **Next:** `glm-rtx-check.sh` tries vLLM's kernels (to see the text), then Marlin for the experts, then Marlin for all 4-bit layers. If none answers correctly, the attention kernel is the suspect, and the RTX route is closed in vLLM 0.32.0; GLM then needs the B200s.

**2026-11-21, GLM check on 2 B200s, job 3430471** (gx24, 23:15–23:48):
- **The hang:** try a1 hung again, in vLLM's all-reduce setup (torch's symmetric-memory `rendezvous`). Try a2 (sockets on loopback, no InfiniBand, vLLM's own all-reduce paths off) started both versions. vLLM uses plain NCCL either way, so the workaround costs nothing.
- **Both versions answer correctly** ("42"), make the tool call, and pass every check but one. That one was a flaw in the test: GLM made the tool call without thinking first. GLM decides itself how long to think, and at reasoning effort high it often skips thinking on easy requests. The smoke test now accepts reasoning in either answer.
- **8-bit:** KV cache 658,902 tokens (2.51× at 262k), a third of the 2M that 16 trials at once need. 44–100 tokens/s per request (16 down to 1 at once), 574 tokens/s in total at 16.
- **4-bit:** KV cache 10,003,981 tokens (38.16×). 63–147 tokens/s per request, 764 in total at 16. It is about 1.4× faster.
- The 4-bit checkpoint is fine, so the noise on the RTX Pro 6000s comes from their kernels.

**2026-11-21, RTX check, job 3433852** (gx33, 21:25–21:37): the first try hung while starting, in vLLM's all-reduce setup (the same hang as on the B200s; the job before it, 3432541, got past it). No kernel was tested. `glm-rtx-check.sh` now uses try a2's settings for every try.

**Next:**
- run `glm-rtx-check.sh` again;
- then choose the frontier setup for `decisions.md`. The candidates are the 4-bit version on 2 B200s, the 8-bit version on 4 B200s (not measured), or the 4-bit version on 4 RTX Pro 6000s, if Marlin works;
- after that, `serve.sh` takes try a2's settings as its default for GLM.

**2026-11-22, how the frontier model is chosen** (grilling on `glm-quantization.md`; the rules are now in `decisions.md`, "Choosing the frontier model"):
- **What decides it:** GPU availability and serving reliability, not the benchmark gap. Every variant uses the same frontier model, so the gap favours no variant.
- **One frontier model for the whole study,** never mixed (`GLOSSARY.md`, "Frontier model"). Your choice, by the evening of Nov 24, once the tests are through.
- **No quality comparison of our own:** ticket 05's side-by-side stays memory and speed only. A 4-bit gap is a stated limitation.
- **The 4-bit checks:** smoke test, 20 tool calls, clean output. Longer reasoning is accepted; collapse into repeated tokens counts as broken, and the 2% stuck-request rule (ticket 14) stays. Throughput is recorded, not pass/fail.
- **Only NVIDIA's 4-bit copy:** vLLM 0.32.0 found no scale mismatch when it loaded it (job 3430610), so Red Hat's copy would bring nothing. On the RTX Pro 6000s, the Marlin retry decides; after that the RTX route is out.
- **DeepSeek-V4-Flash-0731** is downloaded only after the tests, and tested only if no GLM candidate passes.
- **Qwen never takes a B200:** with GLM on RTX Pro 6000s it shares GLM's job and node (4+1 of 8 GPUs); with GLM on B200s it gets its own RTX Pro 6000 job.

**2026-11-22, RTX check, job 3437570** (gx35, 19:36–19:48): **noise with every kernel choice, so the RTX Pro 6000s are out for GLM** (the rule in `decisions.md`).
- **The start worked this time,** with try a2's settings: 2–3 min per try.
- **All three tries gave the same noise:** vLLM's own kernels (`f`), Marlin for the experts (`m`), and Marlin for all 4-bit layers (`mm`). Each wrote 4,096 times "!", the first token in GLM's vocabulary. A model writes only token 0 when its computation produces invalid numbers (NaN), so this is a broken kernel, not a quality problem.
- **So the 4-bit kernels aren't the cause.** The same checkpoint answers correctly on the B200s (job 3430471), so the cause is a part that runs only on this GPU type, most likely the attention kernel (`FLASHINFER_MLA_SPARSE_SM120`) with its packed KV cache format (`fp8_ds_mla`). vLLM 0.32.0 has no alternative to either for this model.
- **Marlin costs little memory:** KV cache 3,323,309 tokens (`m`) and 3,325,423 (`mm`), against 3,390,959 tokens with the default kernels.

**Next:**
- the remaining candidate is the 4-bit version on 2 B200s; the 8-bit version would need 4 B200s at once;
- before you choose, the 4-bit version on 2 B200s still has two of its three checks to pass: one OpenCode session with at least 20 tool calls, and clean output over that session. Its smoke test passed except for the test's own flaw, which is now fixed;
- `serve.sh` takes try a2's settings as its default for GLM.

**2026-11-22, vLLM 0.34.0 imported, RTX check rerun** (jobs 3438344 and 3438345): **the 4-bit GLM answers correctly on 4 RTX Pro 6000s with vLLM 0.34.0.**
- **The import:** the first attempt (job 3438244) failed with "401", because Docker Hub's login token expires after about 5 minutes. `import-vllm.sh` now retries and keeps the finished layers. Job 3438344 then got every layer on its first attempt, in 332 s.
- **Try `n34`** (gx33, 22:40–22:50): vLLM 0.34.0 with its own kernel choice. "42", and the smoke test ALL PASS, including clean English after a tool result. The other two tries didn't run.
  - Startup took 3 min, with no hang under try a2's settings.
  - KV cache: 3,830,684 tokens (14.61× at 262k), almost twice the 2M that 16 trials at once need.
- **What fixed it isn't known:** the kernel names are the same as in 0.32.0 (`technical-notes.md`).
- **Speed, tokens/s per request at 1 / 4 / 8 / 16 at once:**
  - 4 RTX Pro 6000s: 85.6 / 63.4 / 38.6 / 13.3;
  - 2 B200s: 146.8 / 108.3 / 91.2 / 63.4.
- **Output tokens/s in total:** at most 211, at 8 at once, against 764 at 16 on the B200s. Every prompt in this test is new, so it is the worst case.
- **What it may mean for the timeline (rough):** `plan-review.md` estimated about 490 trial-hours, 2.6 days at 8 trials at once, from published speeds of 60–90 tokens/s per request. At the 39 tokens/s measured here at 8 at once, that's about 4–6 days, against 7 days of main runs. The pilot measures the real figure.
- **Changed:**
  - `serve.sh` now uses vLLM 0.34.0 by default (driver 580 or newer).
  - It also applies try a2's link settings to every server (`LINK_FIX=1`); GLM also gets `--disable-custom-all-reduce`.
  - `glm-check.sh` pins its tries to the way they ran.
  - Tested against fakes.

**Next:**
- a test job with both servers on one RTX node (4+1 GPUs), so Qwen is checked on vLLM 0.34.0 too;
- the other two checks: one OpenCode session with at least 20 tool calls, and clean output over it;
- your choice of the frontier setup, by the evening of Nov 24. The candidates:
  - the 4-bit on 4 RTX Pro 6000s: works, two checks left;
  - the 8-bit on 8 RTX Pro 6000s: not run yet (`serve/README.md`);
- after the choice, `decisions.md` "Setup": the model, its GPUs, vLLM 0.34.0 for both servers.

**2026-11-23, both servers on one RTX node (job 3440367) and the 8-bit GLM on 8 RTX Pro 6000s (job 3438346):**
- **Both servers in one job pass** (gx35, 12:02–12:16): the 4-bit GLM on 4 GPUs and Qwen on the fifth, both on vLLM 0.34.0, both smoke tests ALL PASS.
  - **GLM:** KV cache 3,830,684 tokens, the same as in job 3438345. Its throughput matched job 3438345 within 3% (tokens/s per request 84.9 / 63.5 / 37.4 / 13.3), so Qwen next to it costs GLM nothing, and the measurement is reproducible.
  - **Startup took 5 min:** reading GLM's weights from the share took 205 s instead of 78 s, with Qwen loading at the same time.
  - **Qwen on 0.34.0:** KV cache 2,368,733 tokens (0.32.0: 2,401,444). Tokens/s per request 199.8 / 130.0 / 97.2 / 62.7 (0.32.0: 186 / 126 / 92 / 65), and 883 in total at 16 at once.
- **The 8-bit GLM on 8 RTX Pro 6000s hung at startup** (gx33, 12:08–12:21), with try a2's settings.
  - Its last line was "vLLM is using nccl==2.31.2", 35 s after the start. After 10 silent minutes `serve.sh` stopped it.
  - The stack dump shows every process inside the setup of NCCL's communicator for all 8 GPUs (`pynccl.py`, `_init_comm`). That's a different place from the earlier hang in vLLM's own all-reduce setup.
  - `NCCL_DEBUG=INFO` printed nothing, as in every vLLM 0.34.0 run so far, so NCCL's own view is missing (`technical-notes.md`).
  - 4 GPUs of the same node started fine (job 3438345).

**Next:**
- your choice of the frontier setup, by the evening of Nov 24. The 4-bit on 4+1 RTX Pro 6000s is the only GLM setup that runs; the 8-bit would need a whole node plus Qwen elsewhere, and it hangs;
- the remaining two checks for the 4-bit (one OpenCode session with at least 20 tool calls, and clean output over it);
- after the choice, `decisions.md` "Setup".

**2026-11-23, the frontier setup is chosen** (your call): the 4-bit GLM on 4 RTX Pro 6000s, with Qwen on a fifth GPU of the same node, both on vLLM 0.34.0.
- **Recorded:** in `decisions.md` ("Setup": Frontier and Hardware; "Choosing the frontier model").
- **`serve.sh` serves the 4-bit GLM by default** now (`GLM_VARIANT=nvfp4`). So the study's server job is `serve.sh` with no settings, on 5 GPUs.
- **The check for the two open requirements:** `backend/tests/check_frontier_output.py`, with 17 laptop tests; the whole suite and the type check pass. It reads a finished trial's OpenCode database, the frontier agent's session only. It checks:
  - at least 20 tool calls;
  - no tool-call markup (GLM's `<tool_call>`, `<arg_key>`, `<arg_value>`) left in the text or reasoning;
  - clean output: no U+FFFD, no control characters, no character 100 times in a row, no phrase 8 times in a row.

  It also reports, as information, calls OpenCode couldn't match to a tool, calls that ended with an error, and steps cut off at the output limit.
- **It runs on the first B trial on GLM (ticket 09):** `python -m backend.tests.check_frontier_output <the trial's job folder>`.

**2026-11-23, the 4-bit GLM passes its last two checks** in ticket 09's first two B trials on GLM. Both trials were on `spack__spack-52244` and used GLM alone on 4 RTX Pro 6000s (gx35), vLLM 0.34.0. Both were graded with reward 1.0 (11 tests pass). Raw logs: `context/evidence/job-output/b-trial-3440718.txt`, `b-trial-3440823.txt`, and the server jobs `glm-b-trial-3440717.txt`, `glm-b-trial-3440822.txt`.

| | job 3440718 | job 3440823 |
|---|---|---|
| Tool calls (at least 20) | 174 | 144 |
| Calls OpenCode couldn't match to a tool | 0 | 0 |
| Calls that ended with an error | 0 | 2 (the model's own, e.g. a path that doesn't exist) |
| Text and reasoning parts with tool-call markup | 0 of 75 | 0 of 72 |
| Unclean parts | 0 of 75 (107,683 characters) | 0 of 72 (102,710 characters) |
| Steps, and how they ended | 166: 165 tool calls, 1 stop | 140: 139 tool calls, 1 stop |
| Steps cut off at the output limit | 0 | 0 |
| Agent time | 20.8 min | 13.8 min |
| Prompt tokens (cached) | 11,387,969 (97.5%) | 7,889,802 (96.8%) |
| Output tokens | 40,498 | 36,152 |

- **Both checks pass**, so all of `decisions.md`'s conditions for the 4-bit GLM hold. This ticket is done.
- **The fallbacks aren't needed** for now. Neither trial had a step cut off at the output limit or a repeated phrase. Whether they count toward the long-session check's five full-length B trials is ticket 14's call.
- **The second run's `answered-by-the-server-job` FAIL came from `serve.sh`.**
  - When Slurm ends a server job (here the check's `scancel`), its cleanup doesn't run. So job 3440717's `glm.address` stayed behind.
  - Job 3440822 got the same node and port, so the CPU job counted it as answering 8 s before its smoke test had passed.
  - No trial was affected: the trial started a minute after the smoke test.
  - **Fixed:** `serve.sh` now removes a server's address file before starting it, unless the job named in the file still runs (tested with a fake `squeue`). It reaches the cluster with the next `at-push`. On the other side, ticket 09's wait now counts only the address file of the server job it's given.
- **The `no-unexpected-error` FAIL in the B config check** was ticket 09's check, not the server; ticket 09 fixed it (commit fd3737f).

**2026-11-24, the sampling values are confirmed** (your call): each model's own `generation_config.json`, as `serve.sh` already serves them. GLM gets temperature 1.0 and top_p 0.95. Qwen gets temperature 1.0, top_p 0.95, top_k 20, min_p 0 and presence_penalty 0. They're now written in `decisions.md` ("Constants"), next to what the model cards say. Qwen's card recommends 0.6 for precise coding. GLM's card gives no general recommendation; its own coding runs used top_p 1.0. Nothing in `serve.sh` changes.
