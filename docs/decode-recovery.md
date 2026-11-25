# Protected Continuum decoding

Studio saves native Continuum video/audio latent lists and the exact assembly
plan **before** starting VAE decoding. The checkpoint node does not change the
sampler, seed, steps, model, Spectrum, Sparse/Sage settings or native context.
It is an independent decode checkpoint, not a Spectrum prefix-resume feature.

The bundled `H3StudioCheckpointAV` and `H3StudioLoadCheckpointAV` nodes are
provisioned by the existing boot shim. Restart Studio/ComfyUI after updating.
If these nodes or the installed Continuum `H3DecodeCacheHelper` are unavailable,
Studio fails before expensive sampling rather than silently dropping protection.

Video is decoded with the recorded VAE through the native Continuum cache helper
(`Auto`, 256 MiB extra RAM retention, 64 GiB disk quota). Final assembly uses
`Disk-backed`. This reduces accumulation of decoded float32 frames in RAM;
each individual section still needs its native decode working memory. It does
not guarantee prevention of driver/native-library crashes.

## Files and retry

Persistent checkpoints default to `%LOCALAPPDATA%/H3Studio/decode-checkpoints`
on Windows, or `$XDG_CACHE_HOME/H3Studio/decode-checkpoints` (falling back to
`~/.cache`) elsewhere. `H3_STUDIO_CHECKPOINT_DIR` overrides this location.
The decode helper and final assembly use Continuum's configured scratch storage;
ensure that volume has enough room for both decoded sections and assembled frames.

Each job directory contains separate non-pickle safetensors files, checksums,
tensor metadata, VAE filenames and an atomically published `manifest.json`.
An incomplete save has no completion manifest. Missing/changed payloads are
rejected; full SHA-256 verification is performed when loading.

After a VAE/backend failure, `POST /api/jobs/{job_id}/retry` automatically uses
the complete checkpoint if available. This queues a decode/assembly-only graph:
no diffusion sampler, UNet or text encoder. It uses the recorded VAE filenames.
If a decode-only retry loses its checkpoint, retry fails explicitly instead of
falling back to an expensive resample. Saving/loading the queue retains this
behavior. Checkpoints are retained after success; remove unneeded job directories
only after verifying the completed media. Existing jobs without checkpoints
cannot be retroactively recovered.

Full root retries discard obsolete cached Continuum graphs; genuine continuation
prefixes remain distinct. This also avoids the legacy Spectrum-graph error when
loading a saved root queue item.

## Backend failures

A prolonged render with a healthy backend has no new wall-clock timeout.
When history requests fail and health probes also fail continuously for 30 seconds,
the worker reports a backend error instead of remaining at 99%. A transient
failure resets after a successful history/health response. Progress labels identify
checkpoint saving, video/audio decoding and assembly separately.

No checkpoint can recover work produced before this protection was installed.
CPU tests validate persistence, corruption handling, graph ordering and retry;
they do not establish GPU stability or picture/audio quality.
