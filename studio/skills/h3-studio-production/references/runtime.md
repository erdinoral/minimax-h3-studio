# H3 Studio runtime

## Prerequisites and discovery

The skill requires an existing H3 Studio installation for execution, its model files, supported hardware and an agent with local HTTP access. It can draft prompts without those prerequisites. It does not include model licenses, weights, paid APIs or an installation service.

If Pinokio is available, discover the requested app and use its reported ready URL. Otherwise obtain the URL from the user. Inspect `/openapi.json` before mutations. Treat a connection failure as a runtime/connectivity problem, not proof the app is uninstalled.

Read-only operations observed in H3 Studio:
- `GET /api/health`
- `GET /api/jobs` (an object containing a jobs list)
- `GET /api/jobs/{id}`
- `GET /api/h3-models` (selected slots and resolved model filenames)
- `GET /api/h3-acceleration`

Read the existing queue before creating work. An installed model's filename is more reliable than a UI engine label when distinguishing variants.

Music workspace saves use optimistic concurrency: GET `/api/music-workspace/projects/{key}` first and PUT `{name, state, expected_revision}` using the returned `revision` (legacy records start at 0). An existing record rejects missing or stale revisions with 409. On conflict, reload and reconcile the current work; never retry the old state with a newly fetched revision. Named projects and `draft` have independent revisions. This prevents an older open page from overwriting API edits.

Resolve the live Pinokio `ready_url` for every production session; a previously
working port can belong to an old Studio process. Before reporting a submission
as started, verify its returned ID in the user's open Studio production list.
After completion, verify the same ID in its Gallery. Studio holds a data-directory
OS lock across HTTP ports so two queue owners cannot maintain divergent histories.

## Rendering

`POST /api/generate` takes a JSON request. Fields observed include `prompt`, `duration`, `quality`, `aspect`, `seed`, `steps`, `sampler`, `scheduler`, `mode`, `first_frame_name`, `ref_images`, `silent_audio`, `asset_auto_match`, `asset_bindings`, `lora_name`, `lora_strengths`, `prompt_rewriter_enabled`, and `prepare_refine`.

For a standalone test, disable automatic asset matching to avoid inheriting an unrelated active film. An empty `lora_name` and empty strengths map requested no LoRA in the tested version; verify `effective_lora_name` after the job starts. Quality is a string; 736 was resolved to 1280×736 for 16:9 in the observed version. Do not assume all Studio versions or models support every duration.

Upload an image with `POST /api/refs/upload` as multipart `file`; use the returned `name`, not a client filesystem path. I2V uses `first_frame_name`. Ref2VA uses `ref_images` in exact ordered correspondence with its prompt labels. Consult the installed schema for role/guide options.

Known continuation inputs include `continue_from_job_id`, `continuation_method`, `continuum_chunks`, `continuum_segment_prompts` and `continuum_continuity`. Verify capability, parent state and expected section duration first; these are not generic settings for every engine.

The returned job ID is the identity of the submitted render. Save the request and ID immediately. On timeout, examine existing jobs before deciding whether a submission failed. A successful POST means accepted/queued, not rendered.

## Optional client

Python 3, no third-party packages. Supply a base URL explicitly; examples use placeholders that must be replaced.

```text
python scripts/studio_client.py --base-url BASE_URL status
python scripts/studio_client.py --base-url BASE_URL job JOB_ID
python scripts/studio_client.py --base-url BASE_URL submit --request request.json --receipt new-receipt.json
python scripts/studio_client.py --base-url BASE_URL watch JOB_ID --timeout 600
```

The submit operation creates a receipt before sending and refuses to overwrite it. A network failure after submission leaves an unknown state to investigate rather than retrying. Watching never submits, cancels or changes settings. Receipts can contain prompts and should not be published without review.

This small legacy helper validates UUID-formatted video job IDs. Some newer image jobs use compact IDs and image-specific output fields; use their returned IDs and the installed OpenAPI contract directly rather than converting them to a different identifier or expecting every completed job to have a video URL.

## Completion and troubleshooting

`status: done` plus an output is completion evidence. Failed/cancelled jobs are not finished videos. Retrieve a completed clip using its returned URL; `/api/clips/{id}/video` is a known retrieval route. Use `local_path` only on the machine that actually owns the file.

Inspect `effective_spectrum`, `effective_lora_name`, `effective_lora_strength`, `h3_models`, `steps` and dimensions. Spectrum is configured globally in the observed version and evaluated during graph construction; submission-time UI state alone is insufficient. Do not change it while unrelated queued work depends on it.

For an error, preserve the job ID and targeted traceback. Separate Director LLM failures from Comfy/video inference failures. Prompt rewriting can require an available LLM even when manually entered generation would work. Ask for OS, GPU/VRAM, model/provider, fresh/update install and the exact failed operation when logs do not establish the cause. Redact keys and private data before sharing logs.

Do not silently lower resolution, disable requested audio, add acceleration LoRAs or enable automatic refine to make a job finish. Updates belong after a busy queue completes, with a recoverable backup and compatibility check.

Project: https://github.com/erdinoral/minimax-h3-studio
