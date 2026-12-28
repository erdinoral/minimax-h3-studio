# MiniMax H3 Studio

Optional H3 tools: [LightVAE decoder, ColorAnchor, Spectrum and Meridian prerequisites](studio/docs/OPTIONAL_H3_EXTRAS.md).

## Update #8

Comfy binds the model-weight library after startup. A job no longer stops with `AttributeError: 'NoneType' object has no attribute 'hostbuf_allocate'`. The Start log prints `[H3] weight read retry installed`.

Update through Pinokio, then stop and start Studio so Comfy boots again.

## Update #7

Comfy retries a Windows model-weight read that fails with `hostbuf_file_reader_read failed`. The Start log prints `[H3] weight read retry installed`. If the same read fails four times, the job still stops.

Update through Pinokio, then stop and start Studio so Comfy boots again.

## Update #6

A LoRA or base model that stopped halfway is no longer treated as installed. Studio downloads that file again, and Motion plus hardware setup also queue the Ref2VA model. Director replies follow the Studio language. Audio Sync can speak, change a voice, and save a clip for Scene and Director. Motion Character Swap and Face Swap keep the source shot.

Update through Pinokio. Restart Studio when the queue is empty, then reload the browser.

## Update #5

After Update #4, Comfy could fail at start with `module 'server' has no attribute 'PromptServer'`. That was another `server.py` (Studio, or an empty file at the launcher root) being imported instead of Comfy's. Boot no longer puts Studio on Comfy's import path, clears a wrong cached `server` module, and the empty root shim is removed.

Update through Pinokio, then stop and start Studio so Comfy boots again.

## Update #3

Queuing a second clip no longer stops Comfy at 10% with "Server got itself in trouble". A failed clip leaves the render worker open, and an independent clip releases the GPU before it starts. Writing Cinematic as the angle picks one prepared viewpoint.

Update through Pinokio. Restart Studio and Comfy when the queue is empty, then reload the browser.

## Update #2

Character cards send the separate face still with the body view and lock that face. A famous or generic version of the name does not replace the person in the picture. Motion **Character / Object** can scan the source and lock one character, the same way Face Swap locks one face. The music workspace keeps playing after the song ends, without audio, and MP4 export includes every scene; the tail after the song is silent. Gallery clips can be upscaled. The music workspace also has drag reordering, a confirmed remove button, and fullscreen playback.

Update through Pinokio. Restart Studio when the queue is empty, then reload the browser. Existing projects and outputs stay.

## 9.3.2 — Chapter sequences and render pause

Director can process each chapter as one ordered Continuum sequence. Each scene keeps its own prompt; only the sequence's first starting image is used. Sampling can pause at a progress checkpoint and resume the same render, while model memory remains allocated. Video details also provide a minimal diagnostic report. See [9.3.2 release notes](docs/releases/v9.3.2.md).

The experimental H3 Hybrid video engine and its reference-only 30-second duration have been removed. Video engine now offers MiniMax H3 and H3 Singularity. Draft and Medium presets use the official Pika H3 Flex speed LoRA (6 steps · lcm).

### Director: New Video and Continuum children

Scene card actions are **Disable → Duplicate → Regenerate → Delete**. Regenerate repeats only that scene from its recorded render: prompt, reference selection, seed, models, sampling and acceleration settings, and original continuation parent. It creates a separate attempt and keeps the old video. **Produce scene** uses the current card and controls instead. Missing historical settings or reference files are reported rather than silently replaced; legacy clips containing multiple scenes cannot be repeated as a single scene.

Director JSON keeps `mode: "t2v"` as a normal standalone main clip. Consecutive `mode: "continue"` scenes become Continuum children beneath that clip in the production list; each scene retains its ordered prompt. With the Studio native-tail bridge installed, New clips save a bounded AV latent tail and continuations carry 22 frames of motion/audio context, including between memory-bounded child groups. Older clips without this state retain the explicitly reported last-frame handoff. Every continuation section also receives its scene's character/asset references with the same "Picture N is <asset>" ownership lines as the New clip, so two actors do not swap looks mid-chain. Another New Video creates another main clip. Scene cards show the same parent/child arrangement. Existing jobs are preserved; changing scene modes affects future production only. See [native continuation details and limits](studio/docs/NATIVE_CONTINUATION.md).

## 9.3.1 — Director continuity and production reliability

Director references now use fixed Continuum slots, new reference preprocessing defaults to Match Output, and production details distinguish native context from last-frame handoffs. Stop/completion races are guarded, Hybrid models can be selected from subfolders, and Spectrum has presets plus a manual video blend control. See [9.3.1 release notes](docs/releases/v9.3.1.md).

## 9.3.0 — Experimental video workflows and sponsors

Continuum is available as an experimental option, alongside the detailed Scene/Director guide and an intermittent sponsor banner. H3 Refine shipped in this release and has since been removed. See [9.3.0 release notes](docs/releases/v9.3.0.md).

[![Buy me a coffee](https://img.shields.io/badge/Buy_me_a_coffee-Support_Erdin-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/erdindev)

## v9.2.0 — Spectrum acceleration and experimental Hybrid engine

Optional Spectrum acceleration is available below Video engine in Scene and Settings, with an ON/OFF switch, Experimental badge and TR/EN text. Experimental H3 Hybrid selection and reference-only 30-second requests are also included. Sliding-window generation is not included. See the [9.2.0 release notes](docs/releases/v9.2.0.md).

## v9.1.1 — Director fixes, short clips and support

Add scenes directly inside empty chapters, produce all chapters or one chapter explicitly, and export 2–3 second clips using a four-second render followed by trimming. The Support panel now links to Erdin's Buy Me a Coffee page, with aligned chapter actions and a styled repository-star button. See the [9.1.1 release notes](docs/releases/v9.1.1.md).

After updating in Pinokio, stop and start Studio, then reload the browser.

## v9.1.0 — Appearance, Scene audio and creator tools

Appearance settings are now available in the public build under **Settings → Appearance**: choose Orange, Blue or Graphite independently from Modern, Old School or Studio styles. Your choices persist in this browser.

This update also adds single-clip audio input in Scene, categorized film LoRAs, automatic compatible speed presets, an optional shared RefMod switch, managed model storage, H3/Qwen reference asset generation and library reuse fixes. Optional adapter weights are downloaded on demand; HyperFlow remains experimental. See the [9.1 release notes](docs/releases/v9.1.0.md) and [Scene audio guide](docs/scene-audio.md).

After updating in Pinokio, stop and start Studio, then reload the browser to load the new backend, tools and interface.

## v9.0.0 — Film & AI Director update

- **AI Director:** describe your story and target duration inside Director. Your configured LLM creates character/location cards and detailed, editable scenes directly in the film. Existing cast and voice settings are preserved. Review the plan, then start production; JSON import/export remains available.
- **Shared asset references:** explicitly select characters, locations, creatures and vehicles in Scene or Director. Continuations combine the previous final frame with the selected asset references. Standalone Scene no longer silently borrows Director characters by name.
- **Organized LoRAs:** categorized selectors, automatic trigger words from available metadata, and up to three adapters with independent weights. Installed catalog files are reused when downloading.
- **Optional H3 Singularity:** an actual main-model selector in Settings, with a separate approximately 21 GB download. Experimental; improved quality and character identity are not guaranteed. Standard installation keeps MiniMax H3.
- **Production tools:** four vehicle views, individual asset-image deletion, shot review and previewed repairs, and trimmed video/audio reference uploads.
- **Interface polish:** wider Settings forms, responsive LoRA cards, and expanded English/Turkish translations.

**Update:** stop Studio, choose **Update** in Pinokio, then start it again and refresh the browser with **Ctrl+F5**. No reset or model re-download is needed for this app update. AI Director requires a configured, reachable LLM provider. Character likeness and continuation quality still depend on the selected model, adapter and inputs.

See [AI Director](docs/ai-director.md), [optional models](docs/optional-models.md), and [release notes](docs/releases/v9.0.0.md).

<p align="center">
  <img src="github-preview.png" alt="MiniMax H3 Studio" width="640" />
</p>

Pinokio 1-click launcher: [MiniMax H3](https://huggingface.co/MiniMaxAI/MiniMax-H3) in ComfyUI, plus **H3 Studio** (Director, Plan, cinema studio, TR/EN). NVIDIA GPU.

H3 is an omni-modal generative system: it takes text, images, video and audio as context and generates **video with native stereo audio** — 4–15 seconds, 24 FPS, 32 kHz stereo, in a wide range of aspect ratios (21:9 through 9:16). It handles 11 languages of spoken dialogue.

Default output is a 768-pixel short edge, but that is a default, not a limit — see [Resolution](#resolution--you-are-not-capped-at-768p) below for running at 1080p and up.

---

## What this launcher installs

| Component | File | Size |
|---|---|---|
| H3-Encoder (Qwen3-VL-32B) | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | 15.7 GB |
| H3-VisualVAE | `minimax_h3_video_vae_fp16.safetensors` | 5.2 GB |
| H3-AudioVAE | `minimax_h3_audio_vae_fp32.safetensors` | 0.6 GB |
| H3-Base-FL2VA | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | 21.0 GB |
| H3-Base-Ref2VA | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | 21.0 GB |
| **Total weights** | | **~63 GB** |

Plus ComfyUI and its virtualenv (~10 GB).

Needed for every still image, from **Download Models → H3-Image** (22.2 GB): `minimax_h3_image_pruned_int8_convrot.safetensors` and `minimax_h3_image_vae_fp16.safetensors`. It draws Studio's still images and reuses the H3-Encoder above. See [Still images](#still-images-h3-image-only).

### Why these files and not the official ones

The official release is BF16: a single variant is ~144 GB (66 GB transformer + 67 GB text encoder + 10 GB VAE), and both variants plus the diffusers copy total ~290 GB. That does not fit on a normal SSD, and the BF16 transformer alone does not fit in 32 GB of VRAM.

Two reductions are applied, both chosen deliberately:

- **`pruned`** — drops the ~13 B AdaLN-branch parameters. The MiniMax model card states AdaLN modulation outputs "can be precomputed and cached, [so] these parameters do not need to be loaded for inference-only deployment." This is a strict win for inference, not a quality tradeoff. 33 B → ~20 B.
- **`int8_convrot` / `nvfp4_awq`** — rotation-based quantization with ComfyUI's `TensorCoreConvRotW4A4Layout` and `TensorCoreNVFP4Layout`. On Blackwell (RTX 50-series) these map onto native tensor-core instructions.

Net effect: 290 GB → 63 GB, and each model fits in 32 GB of VRAM.

### The cu130 requirement

ComfyUI's `comfy/quant_ops.py` disables the accelerated `comfy-kitchen` CUDA backend when `torch.version.cuda < 13`:

> `WARNING: You need pytorch with cu130 or higher to use optimized CUDA operations.`

Because every weight here is quantized, a cu12x torch build would still *run*, but on a dramatically slower path.

In practice ComfyUI's current `requirements.txt` **already** resolves to a CUDA 13 stack from PyPI — torch 2.13.0 (which depends on `nvidia-cudnn-cu13` / `nvidia-nccl-cu13`), torchvision 0.28.0, torchaudio 2.11.0 — so nothing needs fixing today. This launcher still ships its own `torch.js` pinning those exact versions to the cu130 index (`torch==2.13.0+cu130` etc.) as a **guarantee**: if PyPI's default torch ever reverts to a cu12x build, the launcher keeps working. The pins are equal to what ComfyUI resolves, so the step is a no-op on an up-to-date install rather than a downgrade.

The local `torch.js` also exists because the **stock** `system/examples/torch.js` pins `torch 2.7.0+cu128`, which *would* silently break the quantized path.

### Requirements

- **NVIDIA GPU.** The quantized weights and the cu130 kernels are CUDA-specific. 32 GB VRAM comfortably runs one model at a time; less will work via ComfyUI's automatic offloading, but slower.
- ~75 GB free disk.
- Linux or Windows.

---

## H3 Studio (custom UI)

Start opens **ComfyUI** (backend) and **H3 Studio** (simple front end). Top bar **TR | EN** switches the Studio UI and Director chat language (`h3Prompt` / SCENE stays English). Pinokio menu:

| Menu | Opens |
|---|---|
| **Open H3 Studio** (default) | Custom UI — prompt, 5/10/15s, continue, batch queue, Director, system bar |
| **Open ComfyUI** | Unmodified Comfy node graph (always available) |

Studio never replaces Comfy. If Studio fails, use **Open ComfyUI** as before.

### Latest Studio update

- **Scene workspace:** T2V, I2V, reference-video, continuation, selectable multi-LoRA, queue controls and final-frame continuation that follows the actual previous render.
- **Reference stills:** generate a start/reference image from a prompt with H3-Image or add a local image, then use it in video creation. Image and video results live together in Gallery.
- **Gallery:** separate Video / Photo view, larger previews, prompt details, individual and bulk deletion, plus player previous/next navigation.
- **Director / Cinema:** production types for Film/Trailer, Music Video, Commercial, Intro and Outro; simplified content-first JSON import; character, location and scene bindings; continuous shot chains.
- **Music video planning:** upload a song, add a visual concept and lyrics, create editable lyric timing notes, then prepare a visual clip plan. This assists visual planning; it is not automatic beat-sync or lip-sync.

### Shot review, reference excerpts and LoRA guidance

Vehicle sheets use four full-vehicle views in a 2×2 grid: front, rear, right side and left side. H3-Image draws each as a separately named reference image. Existing vehicle images stay unchanged until the card is regenerated.

**Scene → Asset references** selects individual stills from the active film's character, vehicle, creature and location cards. Refresh after switching films or changing cards. **Preview references** shows the exact ordered asset files and Picture numbers without generating a video. No selection uses names mentioned in the prompt; **No assets** explicitly disables that fallback. Scene selections are saved in this browser for the active film.

Director's shot reference selections now feed the same resolver. Explicit selections take priority over name matching, and **Preview references** is available in the shot inspector. New clips use Ref2VA when assets are present. Continue uses the previous final frame as Picture 1 and asset references from Picture 2 onward, with the final frame also connected as the H3 first-frame guide. Missing files, stale film selection and reference overflow fail before queuing; the image limit is 9, or 8 with an opening frame. Asset references guide appearance rather than replacing the opening composition. This verifies the inputs, not the model's ability to preserve every detail in rendered output.


- Open **Cinema → Shot review** (TR: **Sahne denetimi**). **Basic check** detects empty/identical prompts, malformed dialogue tags and invalid continuation boundaries. **Review with Director** uses your configured LLM to suggest event, dialogue and state-consistency warnings. This reviews written plans, not rendered video quality.
- Select flagged shots → **Repair selected shots** → inspect current/proposed prompts → **Apply preview**. Drafting never saves or queues videos. Only selected shots are changed; approved shots stay intact. Queued/running shots cannot be repaired. Editing the plan, settings, references or active LoRA guidance invalidates the old checkpoint. Checkpoints expire after one hour or a server restart.
- Video references and character voice uploads now offer a preview with exact start/end seconds, 3/5/10-second shortcuts, video filmstrip or audio waveform where supported. **Use selection** creates a separate excerpt (0.1–15 seconds); **Use full file** retains the existing upload behavior. Originals are not overwritten. FFmpeg must be available in the launcher environment.
- Choose LoRAs, then **LoRA guidance** beside the selector. Edit usage recommendations and comma-separated triggers. Guides are saved locally in `studio/data/lora_guidance.json`; a `<filename>.guide.txt` beside a LoRA can also supply initial guidance. Only selected adapters' bounded guides reach Director, scene rewriting and repair; cast/action/dialogue instructions take priority.
- Under **Settings → Advanced H3 models → Video VAE**, the optional **Automatic INT8 ConvRot VAE** profile uses `minimax_h3_video_vae_int8_convrot.safetensors` only when installed and the selected transformer is INT8 ConvRot. Otherwise it falls back to FP16. Manual VAE selections take priority. No weights are downloaded and the default remains FP16; performance gains have not been benchmarked.

API additions (replace `BASE_URL` with the Studio URL reported by Pinokio):

```javascript
const report = await fetch(`${BASE_URL}/api/cinema/review`, {
  method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({film_id: 'YOUR_FILM_ID', semantic: false, lang: 'en'})
}).then(r => r.json());
// POST /api/cinema/review/draft then /apply:
// {checkpoint: report.checkpoint, shot_ids: ['FLAGGED_SHOT_ID']}
// /draft returns read-only patches; /apply saves only selected previewed patches.
```

```python
import httpx
with open('reference.mp4', 'rb') as media:
    response = httpx.post(f'{BASE_URL}/api/refs/upload-video',
        files={'file': ('reference.mp4', media, 'video/mp4')},
        data={'start': '2', 'end': '7'}, timeout=150)
    response.raise_for_status()
    excerpt = response.json()
# /api/refs/upload-audio accepts the same optional start/end fields.
```

```bash
curl "$BASE_URL/api/loras/guidance?file=YOUR_LORA.safetensors"
curl -X POST "$BASE_URL/api/loras/guidance" -H "Content-Type: application/json" \
  -d '{"file":"YOUR_LORA.safetensors","triggers":"trigger","guide":"Creator usage notes"}'
```

### Model downloads in Settings

**Settings → Models & downloads** lists every downloadable weight: the base packs (shared encoder + VAEs, FL2VA, Ref2VA, H3-Image), the optional INT8 text encoder and Singularity engine, and every catalog LoRA. Missing items have an **Install** button and installed items a **Delete** button. **Install all** queues everything missing and shows the total size and free disk space first. Downloads run one at a time and resume from the `.part` file if interrupted. If one item fails (for example disk space or a Civitai LoRA without a key), the queue moves on to the next. Civitai LoRAs are left out of Install all until a Civitai key is saved. Deleting is refused while a generation or download is running, or when a queued job uses the file. Deleting the active Singularity engine switches back to MiniMax.

```bash
curl "$BASE_URL/api/models/downloads"                       # items, installed state, progress, free space
curl -X POST "$BASE_URL/api/models/downloads/install" -H "Content-Type: application/json" -d '{"ids":["ref2va"]}'
curl -X POST "$BASE_URL/api/models/downloads/install" -H "Content-Type: application/json" -d '{"all":true}'
curl -X POST "$BASE_URL/api/models/downloads/cancel"        # stop; the partial file is kept for resume
curl -X POST "$BASE_URL/api/models/downloads/delete" -H "Content-Type: application/json" -d '{"id":"encoder-int8"}'
```

```javascript
const state = await (await fetch(`${BASE_URL}/api/models/downloads`)).json();
const missing = state.items.filter(item => !item.installed).map(item => item.id);
await fetch(`${BASE_URL}/api/models/downloads/install`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ids: missing})});
```

```python
import httpx
state = httpx.get(f'{BASE_URL}/api/models/downloads').json()
print(state['missing'], 'missing,', state['free_bytes'] // 10**9, 'GB free')
httpx.post(f'{BASE_URL}/api/models/downloads/install', json={'all': True}).raise_for_status()
```

### Still images: H3-Image, plus H3 Studio for Director cards

Every still Studio draws uses **MiniMax-H3-Image** in Studio's own ComfyUI: a shot's opening frame, a frame with reference pictures, drawing → frame, and Scene's **Generate with H3-Image** reference and first/last-frame buttons. Qwen-Image and the separate Image Studio app are no longer used. Without the H3-Image files the request fails and names the files to download from **Download Models → H3-Image**.

Director's **Image generation method** switch (saved per film) picks how character/creature/vehicle/location card images are made:

- **H3 Studio** renders a silent 4 s / 20 step H3 clip, keeps its last frame as the card image (split into panels for characters, creatures and vehicles) and deletes the video. Real people tend to look more natural this way. A character reference photo is used as a face lock.
- **H3-Image** (default) draws the card directly; with a reference photo it draws each view from it separately.

Films saved with the older Look Sheets choice open on H3 Studio. In the API, `production_method` `"h3"` selects H3 Studio and `"qwen"` selects H3-Image on `POST /api/cinema/generate-sheet`.

- H3-Image is distilled: 6 steps, cfg 1, no negative prompt; step counts sent by older clients are ignored. Studio renders at about 2048×2048 of area (16:9 is 2560×1440).
- Reference pictures are named `<Picture 1>`…`<Picture 3>` in the prompt.
- Reference views are drawn one at a time at full resolution; a 5-view character sheet took about 5 minutes on a 32 GB GPU.

```bash
# H3-Image availability and how many stills are rendering or waiting
curl "$BASE_URL/api/image-studio/status"
# Draw one reference still and add it to Scene's references
curl -X POST "$BASE_URL/api/image-studio/reference" -H "Content-Type: application/json" \
  -d '{"prompt":"An old fisherman on a harbour pier at dusk","aspect":"16:9"}'
```

```javascript
const ref = await fetch(`${BASE_URL}/api/image-studio/reference`, {
  method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({prompt: 'An old fisherman on a harbour pier at dusk', aspect: '9:16'})
}).then(r => r.json());
// ref.name is the ComfyUI input name to pass as a reference image.
```

```python
import httpx
ref = httpx.post(f'{BASE_URL}/api/image-studio/reference',
    json={'prompt': 'An old fisherman on a harbour pier at dusk', 'aspect': '16:9'}, timeout=1800).json()
```

### Motion: drawing frames, robot takes and long Motion

- **Draw → Create frame → approve → animate.** In **Motion → H3-Image drawing**, draw or load a sketch and press **Create frame**. H3-Image paints one still; nothing is sent to H3 yet. The **Frame approval** card previews it, lets you edit the description and **Create again**, and **Animate this frame** queues exactly one H3 I2V clip. Sending the approval twice returns the existing video job instead of a duplicate. A frame waiting for approval survives a Studio restart.
- **Interpretation.** H3-Image reads the drawing as `<Picture 1>` and keeps the pose, number of people, placement and object contact while completing anatomy, faces and clothes. There is no img2img mode: at 6 distilled steps a partial denoise either keeps the strokes or moves the subjects. Visual quality is not guaranteed; check the frame before animating.
- **Drafts and takes.** The drawing, its tool settings and an un-uploaded robot take are kept in the browser (IndexedDB). A failed robot upload offers **Upload again**, **Download take** (`.mjpeg`) and **Delete take**. Robot takes are encoded locally and no longer require ComfyUI to be open.
- **Long Motion.** All parts of a long Motion Transfer show as one card with per-part progress, the failing part's error and the join state. **Resume from failed part** re-queues only failed parts; **Retry joining** re-runs just the join. Finished parts are not rendered again and one long job is joined at most once at a time.

```javascript
// Create a frame from an uploaded drawing (POST /api/refs/upload first), then approve it.
const frame = await fetch(`${BASE_URL}/api/sketch/frame`, {
  method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({prompt: 'She waves and walks forward.', duration: 5, aspect: '16:9', quality: '736',
    sketch_name: 'UPLOADED_DRAWING.png', sketch_text: 'a girl in a red dress waving',
    sketch_method: 'edit', sketch_fidelity: 'balanced'})
}).then(r => r.json());
// When the job reports status "done" and sketch_state "awaiting_approval":
const {duplicate, job} = await fetch(`${BASE_URL}/api/sketch/${frame.id}/animate`, {
  method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'
}).then(r => r.json());
```

```python
import httpx
caps = httpx.get(f'{BASE_URL}/api/sketch/capabilities').json()
method = 'edit' if caps['methods']['edit']['available'] else 'img2img'
httpx.post(f'{BASE_URL}/api/sketch/FRAME_JOB_ID/regenerate',
           json={'sketch_text': 'a boy holding a kite', 'sketch_method': method}).raise_for_status()
```

```bash
curl -X POST "$BASE_URL/api/motion-transfer/long/LONG_ID/resume"    # re-queue failed parts only
curl -X POST "$BASE_URL/api/motion-transfer/long/LONG_ID/assemble"  # retry the join only
```

### Game / Sprites (first version)

The **Game / Sprites** tab turns one character image into side-view game animations and exports transparent sprite sheets. It reuses the normal H3 reference job, queue, retry and green/blue screen code; it is not a Motion mode.

- **Generate.** Upload one full-body character, pick animations (idle, walk, run and crouch loop; jump, attack, hurt, defeat, cast and victory play once) and queue them. Every animation is a separate H3 job in the **Game** lane, so a failed one can be retried alone. The prompt asks for a fixed camera, a right-facing side view, in-place walking/running, the whole body in frame, no cuts, zoom, motion blur or cast shadow, and the same identity, outfit, colours and held objects. H3 does not guarantee any of this; check the clip.
- **Quality preset.** **Fast** (480p · 16 steps), **Balanced** (608p · 20 steps, default) or **Quality** (736p · 24 steps). Sprite clips never use a speed LoRA. Queueing switches on Spectrum (when installed) and Sol-Attn sparse attention in the shared Studio settings if they are off, like the Scene speed presets; SageAttention stays automatic. These step counts have not been compared on real renders yet.
- **Screen colour.** Studio suggests green or blue from the character's colours; you can override it.
- **Background removal (local, no AI model).** Frames are keyed at source resolution before any downscaling, using an adjustable YCbCr colour tolerance. Screen areas touching the border are removed; enclosed pockets (between arms, body and legs) are removed only when they clearly match the screen (*Enclosed gap tolerance*, 0 turns it off). Edge spill is cleaned, colours near the border are taken from the character, and a three-frame vote steadies only uncertain pixels. **Preview mask** shows source, removed area (magenta) and cutout without exporting anything.
- **Sprite processing.** 32, 64 or 128 px cells (default 64). One scale for the whole animation, nearest-neighbour sampling and hard alpha (no blurred edges). Idle/walk/run/crouch pin the feet and torso; jump and the other one-shots keep their own movement, so a jump keeps its height. Frame count, FPS, an optional shared palette (computed from all frames together), and a manual time range are adjustable. Loops are cut at a detected repeat; the **Loop boundary** view shows the last frames next to the first ones and a seam grade, without claiming the loop is seamless.
- **Reprocess without H3.** The source clip is kept. Changing tolerance, cell size or palette and pressing **Reprocess** only runs the CPU step. An empty or broken mask is reported as failed and produces no export.
- **Export.** One ZIP with `<anim>_sheet.png`, `frames/<anim>_000.png …`, `<anim>.json` and a README. **Set atlas** combines every processed animation of a set (same cell size) into one sheet, one row per animation.

JSON (`format: "h3-studio-sprite-sheet"`, `version: 1`); every `frames[].x/y/w/h` is the exact rectangle in the sheet:

```json
{
  "format": "h3-studio-sprite-sheet", "version": 1,
  "image": "walk_sheet.png", "image_size": {"w": 512, "h": 64},
  "cell": {"w": 64, "h": 64},
  "layout": {"columns": 8, "rows": 1, "order": "row-major"},
  "animations": [{
    "name": "walk", "loop": true, "fps": 10, "frame_duration_ms": 100,
    "pivot": {"x": 32, "y": 62}, "pivot_mode": "locked", "facing": "right",
    "frames": [{"index": 0, "x": 0, "y": 0, "w": 64, "h": 64, "duration_ms": 100,
                "file": "frames/walk_000.png", "source_frame": 31}]
  }],
  "palette": null
}
```

`pivot` is the ground contact point in pixels from a cell's top-left corner (`y` is the row under the feet). Frames face right; mirror them in the engine for left-facing movement.

```javascript
// Upload the character (POST /api/refs/upload returns {name}), then queue animations.
const {set_id, jobs} = await fetch(`${BASE_URL}/api/game/animations`, {
  method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({ref: 'UPLOADED_CHARACTER.png', animations: ['idle', 'walk', 'jump'],
    backdrop: 'green', preset: 'balanced', sprite: {cell: 64}})
}).then(r => r.json());
// When a job reports status "done", process it (again with new settings at any time).
const result = await fetch(`${BASE_URL}/api/game/jobs/${jobs[0].id}/process`, {
  method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({sprite: {cell: 32, palette: 16, tolerance: 26}})
}).then(r => r.json());
if (result.ok) location.href = BASE_URL + result.base_url + result.files.zip;
```

```python
import httpx
hint = httpx.post(f'{BASE_URL}/api/game/backdrop', json={'ref': 'UPLOADED_CHARACTER.png'}).json()
r = httpx.post(f'{BASE_URL}/api/game/jobs/JOB_ID/process', json={'sprite': {'hole_tolerance': 10}}, timeout=600).json()
print(r['ok'], r['status'], r['issues'])
```

```bash
curl "$BASE_URL/api/game/presets"   # animations, sprite defaults and render presets (fast / balanced / quality)
curl -X POST "$BASE_URL/api/game/jobs/JOB_ID/preview" -H "Content-Type: application/json" -d '{"sprite":{"tolerance":24}}'
curl -X POST "$BASE_URL/api/game/sets/SET_ID/atlas"
curl -X POST "$BASE_URL/api/jobs/JOB_ID/retry"   # retry a failed H3 animation
```

### Support

Bugs and ideas: Studio top bar **Destek / Support**, or [GitHub Issues](https://github.com/erdinoral/minimax-h3-studio/issues). Use **Bug** for breakage and **Idea** for improvements.

### H3 Yönetmen (Director persona)

Bottom chat uses the local **H3 Yönetmen** persona (`studio/prompts/director_system.md`) over a Director LLM. Default is **Ollama** (`http://127.0.0.1:11434`). You can also pick **LM Studio** (`http://127.0.0.1:1234/v1`) or **llama.cpp** (`http://127.0.0.1:8080/v1`) — both use the OpenAI-compatible `/v1/chat/completions` API, no cloud key. Cloud providers (OpenAI, NVIDIA NIM, Gemini, Grok, Claude) stay available. The Director interviews for purpose / style / 5·10·15s clips, then returns a FilmBrief + shot list with H3-ready prompts. Every chat turn injects the current shot board (and Direktör studio cards) so the model can see shot text. **Plan** mode is for reading/editing those SCENE prompts without queuing; say “shot 3’ü değiştir” and save, then **Üretime al**. Production still runs on Comfy; on generate a local Ollama model is unloaded to free VRAM. When the last clip in the queue finishes (or you reset production), Studio asks ComfyUI to unload H3 models (`POST /free`) so VRAM is released. Continue / cinema shots in the same batch keep the models loaded between clips.

1. Start a Director backend: Ollama (`ollama serve` + a chat model such as `qwen3:8b`), **or** LM Studio Local Server with a loaded model (Gemma etc.), **or** `llama-server --port 8080`.
2. Pick the provider and model under **Ayarlar → Yönetmen LLM**.
3. Chat or tap chips → when brief is ready: **Sahneye aktar** or **Aktar + kuyruğa al**.

These local servers power **Director / Rewrite only**. H3 video still needs Comfy + DiT weights.

**Music video from a song:** expand the Director dock → **Şarkı seç** → optional concept/lyrics → **Şarkıdan brief**. Studio measures loudness per clip window (not beat-sync) and the Director writes a silent continue chain (same face/wardrobe). Queue with **Üretime al**, keep **Devam zincirine ekle** on, then **Şarkılı final** to mux your track. Face/reference stills in Reference mode help identity further. H3 will not lipsync to the file.

One-time after update (if Studio deps missing):

```text
Pinokio → Install   (or: uv pip install -r studio/requirements.txt inside app/env)
```

Studio talks to Comfy at the URL captured on start (`COMFY_URL`). Bottom bar shows CPU / RAM / GPU / VRAM / disk (ACE-Step–style, horizontal).

## Usage

1. **Install** — clones ComfyUI, installs deps + cu130 torch, downloads all weights, installs workflows, and Studio Python deps.
2. **Start** — launches ComfyUI + H3 Studio; menu switches to **Open H3 Studio** (and **Open ComfyUI**).
3. In Comfy: open the **Workflows** tab and pick one — models are already selected, nothing to wire up:

| Workflow | Mode | Transformer |
|---|---|---|
| **MiniMax H3 - Text to Video (sage3)** | text → video+audio | FL2VA |
| **MiniMax H3 - Image to Video (stock)** | first/last frame → video+audio | FL2VA |
| **MiniMax H3 - Reference to Video (sage3)** | omni-reference → video+audio | Ref2VA |

Ref2VA accepts up to 9 images, 3 video clips and 3 audio clips (12 files max, ≤15 s combined; audio can never be the only input).

These are the official Comfy-Org templates, unmodified except that the two `(sage3)` graphs have a **Patch Sage Attention KJ** node spliced between the `UNETLoader` and the model consumers, set to `sageattn3`. Set that node to **`disabled`** to A/B against stock attention.

> **Auto-open:** which workflow ComfyUI opens on launch is browser localStorage, not a file on disk, so it cannot be preset. ComfyUI's `Comfy.Workflow.Persist` setting (enabled here) reopens the last-used workflow — so open one of these once and it comes back automatically from then on.

**Reinstall Workflows** in the menu restores the three bundled graphs; it overwrites only those files and leaves your own saved workflows alone.

### Prompting

H3's quality depends heavily on prompt structure — the hosted pipeline runs a preprocessing model (H3-Context-IR) that expands your prompt into a long structured description with `integrated_multimodal_description`, `overall_soundscape` and `non_diegetic_music` sections. That module is **not open source**. To get comparable results locally, write prompts in that same structured style; see the prompting guides linked in the sidebar.

Spoken dialogue uses `<d>` tags, e.g. `<d>[English] Follow the wind, live free.</d>`

### LoRA (H3 Studio)

Production **Ayarlar**: named list — **click a LoRA to download it**, then **Uygula**. That attaches the file (and strength). **Steps stay whatever you typed** in the Steps box — a turbo LoRA can run at 4 or 10 (or any count). Sampler is also yours. The list still shows a recommended step count in the hint.

| LoRA | Size | What it does |
|---|---|---|
| **Yok** | — | Default 20 step · `res_multistep` |
| **LightX2V Turbo** | ~1.8 GB | FL2VA 4-step distill · `er_sde` · strength 0.75. New video / first-last only — skipped on Ref / V2V / face. |
| **ErosMax Turbo** | ~1.8 GB | FL2VA 4-step · same skip on Ref / face. |
| **H3 Turbo 6-step EMA** | ~0.8 GB | FL2VA 6-step · same skip on Ref / face. |
| **H3 Turbo v4 EMA** | ~0.7 GB | FL2VA turbo (`step600` is training, not 4 inference steps) — set steps yourself. |
| **H3 Realism People** | ~125 MB | T2V / I2V / Ref · keeps your step/sampler. |
| **Cinematic Look (DY)** | ~148 MB | Film texture · trigger `DY` · tensor-error fix · T2V + Ref. |
| **Better Motion** | ~296 MB | Movement quality · strength 0.4–0.8 · T2V + Ref. |
| **Spatial & Physics** | ~148 MB | Collision / gravity / objects · stacks with turbo. |
| **Ref2V Turbo (8 step)** | ~933 MB | Ref/face only · 8-step · skipped on T2V (fills the Ref turbo gap). |
| **Photoreal still** | ~148 MB | Character/location sheets only · trigger `ph0t0r34l` · **not** applied to the video queue. |
Missing files download into `app/models/loras` from Hugging Face when you click the name (or **Uygula**). Same files are also in Pinokio **Download Models**.

Drop extra H3 `.safetensors` via **LoRA ekle**, paste a Hugging Face **resolve** URL into **URL’den al**, or copy the file into `app/models/loras` — they appear in the same list. Studio hides SDXL / Pony / Wan / Flux / ClipProj files; those are not MiniMax H3 video LoRAs. Catalog hints may mention 4-step / 6-step as a recommendation only.

Cinema studio has the **same LoRA list** next to duration/steps (film-wide; still-only rows stay in the shop). Character identity comes from image references: use **Yüz referansı** or a Direktör still (Ref2VA). If **Photoreal still** is on disk, sheet jobs pick it automatically.

**Post-pass (one, no community workflow JSON):** next to quality chips — **1.5× upscale** (`ImageScaleBy` lanczos) or **24→48 VFI** when a FILM/RIFE file is in `app/models/frame_interpolation`. Not both.

```text
GET  /api/loras
POST /api/loras/download   # { id } catalog entry with a url (downloadable: true)
POST /api/loras/upload     # multipart .safetensors
POST /api/loras/import     # { url, filename? } direct HF / .safetensors link
```

### H3 Multishot — Kesintisiz zincir (Seamless Chain)

[ComfyUI-H3-Multishot](https://github.com/jlucasmcrell/ComfyUI-H3-Multishot) (jlucasmcrell) is a **custom node pack**, not a LoRA. It welds 10–15s H3 blocks into **one take** (picture + audio, no cut at the join). Studio queues that as a single Comfy graph (`H3MultishotSampler`, CORE path — last-frame hand-off, no Motion-Context / JoyEcho). v2.7: decoded frames pass through **`H3ChainNormalize`** (colour/texture drift) and optional character **voice clips** (`voice_ref` / `_2` / `_3`) from the character card.

Studio enables `preview_first_shot` for Multishot jobs. Once shot 1 decodes, the pack writes an early MP4 under `app/output/video/H3_FIRSTSHOT/`; this does not change the final chain. Studio keeps `low_ram_master` off because its current final-output graph consumes the in-memory master frames.

In Scene settings, **Fast draft preview (TAE)** is an opt-in for testing composition and motion. It replaces only the video VAE decode with the Multishot pack's `H3TAEDecode`; sampling and audio still run normally. Expect softer, less accurate textures than a final render. Install [Kijai's H3 TAE checkpoint](https://huggingface.co/Kijai/MiniMax-H3-TAE) as `app/models/vae_approx/taeh3.safetensors` and restart ComfyUI before using it. If the checkbox is off, the normal video VAE path is unchanged.

**Install (existing Pinokio install):** menu **Download Models → H3 Multishot (Seamless Chain) nodes**, or **Update**. Then **Stop → Start** so Comfy loads the pack.

**Cinema:** **Kesintisiz zincir** (on when the pack is present). Shot texts are joined with `---` and render as one clip per **take** (max 8 shots, e.g. 8×5s = 40s). In JSON, `takes[]` is the scene list of **one continuing film**: “5 sahneli” = 5 takes × 8 shots (Sahne 1…5), then concat. A flat `sections[]` list still auto-chunks every 8. Pack limit is 8 shots **per take**, not per film. Uncheck it to use the older per-shot Continue chain (last-frame I2V, up to 80 shots).

**Continuum JSON** (`h3-cinema-seamless/v1`): Direktör → **JSON → Continuum örneği**. You fill only `_user.scenes` + `_user.about`, send the file to an AI. It writes detailed author fields; Studio composes the official H3 three-block prompt (`integrated_multimodal_description` / `overall_soundscape` / `non_diegetic_music`). Delete `_instructions` + `_user`, import, then **Üret**. Each take renders as one Continuum chain (Multishot is the fallback). Do not add portraits. **Karakter / mekan örneği** (`h3-cinema/v1`) is the face-lock package for the Character / location mode (same `_user` brief).

Both packages accept an optional `chapter` on each section (or on a `takes[]` block). Continue chains never cross a chapter boundary, so chapters survive import and export. Sections also accept `duration` (4–15 s); exported sections keep `chapter`, `take_index` and `take_title`.

```text
GET  /api/cinema/json-template              # 12×5s Film (h3-cinema/v1)
GET  /api/cinema/json-template?kind=seamless  # takes[] Kesintisiz (h3-cinema-seamless/v1)
POST /api/cinema/import-json                # { payload, mode: replace|merge }
POST /api/cinema/produce                    # seamless: true → one job per take (max 8 shots each)
```

```javascript
const tmpl = await fetch("/api/cinema/json-template?kind=seamless").then((r) => r.json());
// fill tmpl.title / characters / takes[].sections, delete tmpl._instructions
await fetch("/api/cinema/import-json", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ payload: tmpl, mode: "replace" }),
});
await fetch("/api/cinema/produce", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ seamless: true, duration: 10, prepare_sheets: false }),
});
```

```python
import requests
base = "http://127.0.0.1:8787"
pkg = requests.get(f"{base}/api/cinema/json-template", params={"kind": "seamless"}).json()
pkg.pop("_instructions", None)
# fill pkg["title"], pkg["characters"], pkg["sections"]
requests.post(f"{base}/api/cinema/import-json", json={"payload": pkg, "mode": "replace"})
requests.post(f"{base}/api/cinema/produce", json={"seamless": True, "duration": 10, "prepare_sheets": False})
```

```bash
curl -s "http://127.0.0.1:8787/api/cinema/json-template?kind=seamless" -o take.json
# fill take.json, delete _instructions
curl -s -X POST http://127.0.0.1:8787/api/cinema/import-json \
  -H "Content-Type: application/json" \
  -d "{\"payload\":$(cat take.json),\"mode\":\"replace\"}"
```

Optional full v2 extras (LLM writer, `context_pin`, accelerators) stay out of Studio; CORE + v2.7 normalize / voice refs is enough for cinema. Continuum (chunked latent long-form) is not installed this round.

### Direktör · Sinema stüdyosu

**Sahne → Direktör** opens a two-column cinema studio for long-form films.

- **Sol sütun (üst/alt):** **Karakter ekle+** opens a card (name, description, reference still). **Mekan ekle+** is the same for locations (region name, description, still).
- **Film setup presets:** the first pill (**Ön ayar / Preset**) fills camera, color palette, lighting, era, purpose, style, and audio mode. You can still override any pill afterwards. **Auto** clears those locks.
- **Gallery delete** removes the card and the files: studio clip, last frame, Comfy `app/output/video/H3_Studio` copy, and uploaded last-frame stills.
- **Kalite:** duration, 480/720/1080, steps, film LoRA, and **Kesintisiz zincir** live in this panel and drive the queue.
- **Ses / müzik (Higgsfield film):** H3 cannot emit the *same* song on every shot — each clip invents a new score. **Diyalog + SFX** mode forbids generated BGM, locks each character’s **Ses tarifi** into every prompt, then you upload **one** film track and **Aynı müziği filme karıştır** after the queue finishes (dialogue stays; the score is mixed underneath). Do not use the music-video mux here — that *replaces* audio and kills speech.
- **Sağ sütun — shot listesi:** write a shot, then **+ Yeni video** (t2v / new chain) or **+ Continue** (last frame of the previous shot). Tags on each card can flip the mode later.
- Mention a character or location **name** in a shot — that still is attached on New Video shots (Ref2VA). Continue shots keep last-frame I2V and put identity in the prompt text.

#### Film modu — 1 dakikalık film reçetesi (TR)

Uzun filmlerde **New Video / Continue** ile uğraşmak yerine **Film modu** panelini kullan:

1. **Karakterler:** her role **2–3 yüz stilli** yükle; shot metninde çağrı adını kullan (`@Ayşe`).
2. **H3 Yönetmen:** “1 dakikalık film, 10 saniyelik klipler, karakterler …” de → Plan kaydet (**Sinema’ya aktar**).
3. **Film modu:** hedef **60 sn**, klip **10 sn**, segment **6 shot** (dengeli: 2 segment × 6).
4. **Otomatik devam/kes** açıkken shot kartlarında T2V/Continue gizlenir; sistem `linkToPrev` + yüz kilidini uygular.
5. **Film modu · kuyruğa al** → segment 1 kuyruğa girer; bitince segment 2 otomatik; **Bitince birleştir** ile tek MP4.
6. Yönetmen **Üretime al** (Sinema açıkken) artık düz batch yerine **`/api/cinema/produce`** kullanır (karakter stilleri + akıllı continue).

Still eksik karakterler sarı uyarı ile gösterilir — kimlik için still şart.

```text
POST /api/cinema/produce-film   # segmentli üretim (total_sec, clip_sec, segment_size)
GET  /api/cinema/film-plan      # segment durumu
POST /api/cinema/film-plan/concat
POST /api/clips/concat          # seçili klipleri birleştir
```

```javascript
// 1 dakika · 10 sn klip · 6’lı segment
await fetch("/api/cinema/produce-film", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    total_sec: 60,
    clip_sec: 10,
    segment_size: 6,
    reset_plan: true,
    auto_concat: true,
  }),
});
// Segment 2 otomatik (UI) veya:
await fetch("/api/cinema/produce-film", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ advance: true, reset_plan: false }),
});
await fetch("/api/cinema/film-plan/concat", { method: "POST" });
```

```python
import requests
base = "http://127.0.0.1:8787"
requests.post(f"{base}/api/cinema/produce-film", json={
    "total_sec": 60, "clip_sec": 10, "segment_size": 6, "reset_plan": True,
})
# … wait for segments …
requests.post(f"{base}/api/cinema/film-plan/concat")
```

```bash
curl -s -X POST http://127.0.0.1:8787/api/cinema/produce-film \
  -H "Content-Type: application/json" \
  -d '{"total_sec":60,"clip_sec":10,"segment_size":6,"reset_plan":true}'
```

```text
GET  /api/cinema
PUT  /api/cinema
POST /api/cinema/character
POST /api/cinema/location
POST /api/cinema/produce   # shots with take_index, or flat list packed every 8; seamless: true
                          # optional post_pass: "" | "upscale" | "vfi"
POST /api/cinema/produce-film
GET  /api/cinema/film-plan
POST /api/cinema/film-plan/concat
POST /api/cinema/mux       # concat clips, keep dialogue, mix one score
POST /api/clips/concat
                          # concat/mux: level_audio (-16 LUFS per clip), color_match (per scene) — both default true
POST /api/cinema/lint      # { shots?, duration? } pre-production prompt check, queues nothing
POST /api/cinema/redo-failed  # re-queue the active film's failed / cancelled shots
GET  /api/cinema/final/{batch_id}
POST /api/director/chat            # plan_mode: true → shot tahtasını görür, patch ile düzenler
POST /api/director/plan            # { session_id, shots, apply_cinema } Plan kaydet / stüdyoya aktar
POST /api/director/commit          # cinema_studio → cinema/produce + face lock
GET  /api/llm/settings
GET  /api/llm/models               # ?provider=gemini|ollama|lmstudio|llamacpp|…  (does not switch saved provider)
POST /api/llm/settings             # provider: ollama | lmstudio | llamacpp | openai | nvidia | gemini | grok | claude
```

```javascript
await fetch("/api/llm/settings", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    provider: "lmstudio",
    lmstudio_base_url: "http://127.0.0.1:1234/v1",
    lmstudio_model: "google/gemma-4-e4b",
  }),
});
```

```python
import requests
requests.post("http://127.0.0.1:8787/api/llm/settings", json={
    "provider": "llamacpp",
    "llamacpp_base_url": "http://127.0.0.1:8080/v1",
    "llamacpp_model": "gemma-4-e4b",
})
```

```bash
curl -s -X POST http://127.0.0.1:8787/api/llm/settings \
  -H "Content-Type: application/json" \
  -d '{"provider":"lmstudio","lmstudio_base_url":"http://127.0.0.1:1234/v1"}'
```

```bash
# Curl — produce a film (dialogue+SFX, no generated BGM), then mix one score
curl -s -X POST http://127.0.0.1:8787/api/cinema/produce \
  -H "Content-Type: application/json" \
  -d '{"shots":[{"text":"Ada walks into Rooftop.","mode":"t2v"}],"audio":{"mode":"film","score_id":"MUSIC_ID"}}'

curl -s -X POST http://127.0.0.1:8787/api/cinema/mux \
  -H "Content-Type: application/json" \
  -d '{"batch_id":"BATCH","score_id":"MUSIC_ID"}'
```

```javascript
await fetch("/api/cinema/produce", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    shots: [{ text: "Ada walks into Rooftop.", mode: "t2v" }],
    audio: { mode: "film", score_id: musicId },
  }),
});
const mux = await fetch("/api/cinema/mux", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ score_id: musicId }),
}).then((r) => r.json());
window.open(mux.final_url);
```

```python
import requests
base = "http://127.0.0.1:8787"
requests.post(f"{base}/api/cinema/produce", json={
    "shots": [{"text": "Ada walks into Rooftop.", "mode": "t2v"}],
    "audio": {"mode": "film", "score_id": music_id},
})
mux = requests.post(f"{base}/api/cinema/mux", json={"score_id": music_id}).json()
print(mux["final_url"])
```

#### Üretim öncesi kontrol · hatalıları yeniden üret · birleştirme cilası / Pre-production check · redo failed · concat polish

- **Tümünü üret** önce `/api/cinema/lint` çağırır. Hata veya uyarı varsa listeyi gösterip onay ister: kapanmamış `<d>`, `<d>` içindeki karakter adı (H3 adı da okur), film dilinden farklı diyalog etiketi, klip süresine sığmayan diyalog, sessiz filmde diyalog, ilk sahnede Devam modu, çok kısa prompt, metinde adı geçtiği halde sahnenin asset seçiminde olmayan karakter (`cast_unbound` — referans ve oyuncu kilidi almaz). Görseli olmayan karakterler yalnızca bilgi olarak döner. / **Produce all** runs `/api/cinema/lint` first and asks for confirmation on errors or warnings.
- **Hatalıları yeniden üret**, aktif filmin hata veren veya iptal edilen shot'larını aynı ayarlarla kuyruğa geri alır. Bitmiş ya da kuyrukta olan shot'lara dokunmaz. / **Redo failed shots** re-queues the active film's failed or cancelled shots and leaves finished or queued ones alone.
- Birleştirme (`/api/clips/concat`, `/api/cinema/concat`, `/api/cinema/mux`) her klibin sesini -16 LUFS'a çeker. Oda sesi gibi sessiz klipler olduğu gibi kalır, tepe sinyali -1 dBTP'yi aşmaz. Aynı sahnedeki kliplerin parlaklık ve renk tonu sahnenin ilk klibine yaklaştırılır, büyük sıçramalar sahne geçişi sayılır. Kapatmak için `level_audio: false` / `color_match: false`. Yanıttaki `polish` alanı uygulanan kazancı ve ofsetleri gösterir. / Concat levels each clip to -16 LUFS and matches color within a scene; turn off with `level_audio: false` / `color_match: false`. The `polish` field reports what was applied.

```javascript
const lint = await fetch("/api/cinema/lint", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).then((r) => r.json());
console.log(lint.counts, lint.issues); // [{ level, code, index, shot_id, params }]
const redo = await fetch("/api/cinema/redo-failed", { method: "POST" }).then((r) => r.json());
console.log(redo.count, redo.never_made);
const joined = await fetch("/api/clips/concat", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ job_ids: ["JOB1", "JOB2"], color_match: false }),
}).then((r) => r.json());
console.log(joined.polish); // { audio_gain_db, color_offsets, audio_leveled, color_matched }
```

```python
import requests
base = "http://127.0.0.1:8787"
print(requests.post(f"{base}/api/cinema/lint", json={"duration": 5}).json()["issues"])
print(requests.post(f"{base}/api/cinema/redo-failed").json())
print(requests.post(f"{base}/api/clips/concat", json={"job_ids": ["JOB1", "JOB2"], "level_audio": True}).json()["polish"])
```

```bash
curl -s -X POST http://127.0.0.1:8787/api/cinema/lint -H "Content-Type: application/json" -d '{}'
curl -s -X POST http://127.0.0.1:8787/api/cinema/redo-failed
curl -s -X POST http://127.0.0.1:8787/api/cinema/concat -H "Content-Type: application/json" -d '{"batch_id":"BATCH","color_match":false}'
```

### Resolution — you are not capped at 768p

The nodes take explicit `width` / `height` inputs (default **1344×768**, max `MAX_RESOLUTION` = 16384), so you can generate natively at 1920×1088 or higher. 768 is the *default* short edge and the resolution H3 was primarily trained at — not a ceiling.

The `MAX_PIXELS = 768*1344` constant in `nodes_minimax_h3.py` is easy to misread: it lives in `adapt_canvas()`, which is called in exactly one place — sizing **reference video** clips in the Ref2VA node. It never touches your output canvas.

Cost scales steeply with pixel count. Community figures on a 32 GB RTX 5090 at 1920×1088, INT8:

| Job | Time |
|---|---|
| 5 s, with sage-attention | ~8.4 min |
| 10 s, with sage-attention | ~23 min |
| 10 s, 20 steps, without | ~58 min |

So 1080p is very much usable — it just costs time, and quality is reportedly better than 768p. Practical levers (besides LoRA): **shorter clips**, **480p/720p**, **15 steps**, **silent decode** on music videos. Studio has **Taslak / Draft** (5s · 480p · 4 steps) and **Orta / Medium** (5s · 736p · 15 steps). Draft selects the speed adapter per graph:

| Graph | Modes | Draft adapter |
|---|---|---|
| FL2VA | New video without references, first frame, first–last frame, last-frame Continue, Continuum without references | LightX2V FL2V v1.2 (4 steps, `er_sde`) |
| Ref2VA | Face lock / references, V2V, audio continue, Director scenes with asset cards, Continuum with references | LightX2V Ref2V (4 steps, `er_sde`) |

Draft downloads the missing FL2VA adapter (LightX2V Ref2V must already be downloaded for Ref2VA shots), preserves character/style adapters, and waits for the download before submitting. The current engine and Spectrum blend remain selected, and subsequent manual step changes are respected. Studio graphs do **not** patch Sage Attention; instead `comfy_boot.py` starts ComfyUI with `--use-sage-attention` whenever the SageAttention 2 package from `torch.js` is installed (RTX 20 and newer). On an RTX 5060 Ti this was about 5% faster with no visible quality change.

See **SageAttention 3** below if you want those kernels in Comfy itself; H3 Studio no longer uses them.

At 1080p the working set exceeds 32 GB of VRAM, so ComfyUI offloads to system RAM. Your 93 GB is comfortable for this.

### SageAttention 3 (Blackwell FP4) — optional, menu-installable

RTX 50-series only. **Install SageAttention 3** in the menu builds the FP4 attention kernels from source. Measured on this exact stack (RTX 5090, sm_120, torch 2.13.0+cu130), sage3 vs PyTorch SDPA:

| shape (B,H,L,D) | pytorch | sage3 | speedup |
|---|---|---|---|
| (1, 24, 4096, 128) | 1.25 ms | 0.51 ms | **2.44×** |
| (1, 24, 16384, 128) | 18.54 ms | 6.03 ms | **3.07×** |
| (1, 16, 32768, 128) | 48.77 ms | 14.70 ms | **3.32×** |

The gain grows with sequence length — H3 packs video and audio into one long sequence, so higher resolution and longer clips benefit most.

**What the script does:** installs a private CUDA 13.0 toolkit into `./cuda13` (~4.9 GB), clones `thu-ml/SageAttention`, compiles `sageattn3` for `sm_120a` (CUTLASS is auto-cloned; 15–25 min), installs the wheel, adds ComfyUI-KJNodes, then runs a live kernel check before marking success.

The private toolkit is required because `torch/utils/cpp_extension.py` **raises** on a CUDA *major* mismatch, and Pinokio's bundled nvcc is 12.8 while our torch is cu130. Toolkit 13.0 matches torch's 13.0 exactly — not even a minor-version warning.

**How to actually use it.** `--use-sage-attention` will *not* select it — that flag picks SageAttention 1/2 and needs the separate `sageattention` package. ComfyUI registers this build as the `sage3` attention function, selected per-model via `transformer_options["optimized_attention_override"]`. Add KJNodes' **"Patch Sage Attention KJ"** node between your model loader and the sampler, mode **`sageattn3`**.

**Caveats, honestly:**
- Upstream validates SageAttention 3 on CogVideoX-2B, HunyuanVideo, Mochi and image models. **MiniMax H3 is not on that list**, and upstream explicitly warns it "does not guarantee lossless acceleration for all models." A/B it before trusting it on final renders.
- Against reference SDPA on random tensors it shows ~19% mean relative deviation. That is inherent to 4-bit attention and the metric is harsh on random inputs (real attention is far more peaked), but it is not free.
- ComfyUI bypasses it entirely when `dim_head >= 256 or N <= 1024` (`attention.py:643`), falling back to PyTorch attention.
- The widely-circulated WSL2 build report needs `PYTORCH_CUDA_ALLOC_CONF=backend:native` and a `libcuda.so` symlink. **Neither applies here** — verified working under ComfyUI's default `cudaMallocAsync` on native Linux. That report also predates official cu130 wheels (it built PyTorch from source) and concluded the low-level `fp4attn_cuda` / `fp4quant_cuda` kernels were unavailable; this build produces both.

### Not included

**H3-Regenerate-2K** has not been open-sourced by MiniMax. That is the *in-context regeneration* module — it feeds the 768p result plus the original context back through H3 to recover fine detail (small text, textures) that plain upscaling has to invent. Generating directly at high resolution, as above, is a different and cruder path to a big frame; it does not reproduce what Regenerate-2K does. The official 2K pipeline remains API-only.

---

## Menu

| Item | Effect |
|---|---|
| **Start** | Launch ComfyUI and H3 Studio |
| **Download Models** | Fetch any variant not currently on disk |
| **Manage Disk Space** | Delete either transformer independently (21 GB each), re-downloadable later |
| **Update** | Pull the latest launcher and Studio, then sync the backend: `git pull` ComfyUI + custom nodes, apply the pinned node versions, reinstall ComfyUI and Studio packages, restore cu130 torch |
| **Switch version** | Move to an earlier release (or back to the latest) and sync the backend for it |
| **Auto-update on Start** | Off by default. When On, Start pulls launcher updates before launching |
| **Reset** | Delete ComfyUI and its venv. **Weights are kept** — they live on a Pinokio virtual drive, so a reset does not re-download 63 GB |

Weights are stored on a virtual drive under `PINOKIO_HOME/drive/drives/peers/`, linked into `app/models/`. Any peer ComfyUI install shares the same files rather than duplicating them.

### Updates and earlier versions

Start does not change the installed version unless **Auto-update on Start** is switched on, so a working setup stays as it is until you choose **Update**.

New code never runs on an old backend. Whenever the scripts that pin ComfyUI, custom nodes or packages changed since the last sync (after an update, a version switch, Pinokio's own version switch or an auto-update), Start runs the backend sync once before launching. A Studio-only change starts right away.

**Switch version** lists releases from v9.4 on (the first one that includes the switcher) and keeps `studio/data` (films, gallery, settings) and the downloaded models. ComfyUI itself is not pinned, so an earlier release still runs on the newest ComfyUI. **Update** returns to the latest version.

Moving Pinokio to another drive: copy or reinstall, then copy `studio/data` into the new install. Each install only changes its own folder.

---

## Troubleshooting

### ComfyUI fails to start with `NameError: name 'List' is not defined`

If the traceback ends in `comfy_kitchen/backends/eager/conv3d.py`, stop Studio and run **Update** in Pinokio to sync ComfyUI and its dependencies. If the same traceback persists, `comfy-kitchen` 0.2.40 is a reported workaround. Run the command from the Studio launcher directory and restart Studio afterward. A later Pinokio update may restore the version requested by ComfyUI.

```powershell
uv pip install --python app/env/Scripts/python.exe comfy-kitchen==0.2.40
```

```bash
uv pip install --python app/env/bin/python comfy-kitchen==0.2.40
```

### Where is Face Swap in v9.4.0?

Open **Motion → Motion Transfer**, add the source video and a clear photo of the target face, then leave the prompt empty and generate. The empty prompt activates Face Swap in v9.4.0. In builds with the **Face Swap** checkbox, enable it under **Motion Transfer**. Those builds also let you enter a prompt while Face Swap is enabled.

### Web UI is blank inside the Pinokio app, but works in an external browser

Not a launcher fault — Pinokio's HTTPS reverse proxy (**Caddy**) is missing. Caddy is what serves the `http://localhost:<PORT>` → `https://<PORT>.localhost` endpoints that Pinokio's *embedded* browser loads. Without it the webview has nothing to fetch, while `http://127.0.0.1:<PORT>` keeps working fine in a normal browser.

This affects **every** Pinokio app, not just this one — a quick way to confirm is to open another installed app's Web UI and see if it is blank too.

Diagnose:

```bash
grep -i caddy ~/pinokio/logs/stdout.txt | tail -3
#   caddy version undefined
#   caddy coerced null
#   caddy satisfied? false        <- proxy unavailable

curl -s -o /dev/null -w '%{http_code}\n' http://localhost:2019/config/   # Caddy admin API
pterm which caddy                                                        # should print a path
```

Fix — install Caddy where Pinokio looks for it, then **restart Pinokio** so it re-runs the dependency check and starts the proxy:

```bash
conda install -y -n base -c conda-forge caddy
```

(A distro package works too — on Arch/CachyOS `caddy` is in the repos — but the conda route matches how Pinokio manages its other bundled binaries and is what its `satisfied?` check inspects.)

Verify after restarting: `pterm which caddy` resolves, `http://localhost:2019/config/` answers, and `https://<PORT>.localhost` loads.

### Checking the app is actually up

`http://127.0.0.1:8188` returning HTTP 200 means ComfyUI is healthy regardless of what the embedded view shows. If the sidebar shows **Open Web UI**, `start.js` captured the URL correctly and the launcher is working.

## API

ComfyUI exposes an HTTP API on the same port as the web UI. The reliable way to build a request body:

1. Open an H3 template in ComfyUI and configure it.
2. Enable **Settings → Lite Graph → Enable dev mode options**.
3. **Workflow → Export (API)** to save `workflow_api.json`.

That file is the `prompt` object below. Find node IDs for the prompt text and the model loader by matching the `class_type` / `_meta.title` fields, then overwrite their `inputs` per request.

Replace `PORT` with the port shown in the Pinokio terminal.

### curl

```bash
BASE=http://127.0.0.1:PORT

# Queue a job. workflow_api.json must be wrapped as {"prompt": {...}}
PROMPT_ID=$(jq -n --slurpfile w workflow_api.json '{prompt: $w[0]}' \
  | curl -s -X POST "$BASE/prompt" -H 'Content-Type: application/json' -d @- \
  | jq -r '.prompt_id')

# Poll until the job appears in history
until curl -s "$BASE/history/$PROMPT_ID" | jq -e 'keys|length>0' >/dev/null; do sleep 5; done

# Download every output file the job produced
curl -s "$BASE/history/$PROMPT_ID" \
  | jq -r --arg id "$PROMPT_ID" '.[$id].outputs[] | (.gifs//.videos//.images//[])[]
      | "filename=\(.filename)&subfolder=\(.subfolder)&type=\(.type)"' \
  | while read -r q; do
      curl -s -o "$(echo "$q" | sed 's/.*filename=\([^&]*\).*/\1/')" "$BASE/view?$q"
    done
```

### Python

```python
import json, time, requests

BASE = "http://127.0.0.1:PORT"

with open("workflow_api.json") as f:
    prompt = json.load(f)

# Example: point the positive prompt node at new text.
# Look up the real node id in your exported workflow.
prompt["6"]["inputs"]["text"] = (
    "[Shot 1] Cinematic wide shot, slow push in. "
    "<d>[English] Follow the wind, live free.</d>"
)

prompt_id = requests.post(f"{BASE}/prompt", json={"prompt": prompt}).json()["prompt_id"]

while True:
    history = requests.get(f"{BASE}/history/{prompt_id}").json()
    if history:
        break
    time.sleep(5)

for node in history[prompt_id]["outputs"].values():
    for item in node.get("gifs", []) + node.get("videos", []) + node.get("images", []):
        data = requests.get(f"{BASE}/view", params={
            "filename":  item["filename"],
            "subfolder": item["subfolder"],
            "type":      item["type"],
        }).content
        with open(item["filename"], "wb") as f:
            f.write(data)
        print("saved", item["filename"])
```

### JavaScript

```javascript
import fs from "node:fs/promises";

const BASE = "http://127.0.0.1:PORT";

const prompt = JSON.parse(await fs.readFile("workflow_api.json", "utf8"));
prompt["6"].inputs.text = "[Shot 1] Cinematic wide shot, slow push in.";

const res = await fetch(`${BASE}/prompt`, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ prompt }),
});
const { prompt_id } = await res.json();

let history;
while (true) {
  history = await (await fetch(`${BASE}/history/${prompt_id}`)).json();
  if (Object.keys(history).length) break;
  await new Promise((r) => setTimeout(r, 5000));
}

for (const node of Object.values(history[prompt_id].outputs)) {
  for (const item of [...(node.gifs ?? []), ...(node.videos ?? []), ...(node.images ?? [])]) {
    const q = new URLSearchParams({
      filename: item.filename,
      subfolder: item.subfolder,
      type: item.type,
    });
    const buf = Buffer.from(await (await fetch(`${BASE}/view?${q}`)).arrayBuffer());
    await fs.writeFile(item.filename, buf);
    console.log("saved", item.filename);
  }
}
```

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/prompt` | Queue `{"prompt": <workflow_api>}`; returns `prompt_id` |
| `GET` | `/history/{prompt_id}` | Job result; empty object until finished |
| `GET` | `/view?filename=&subfolder=&type=` | Fetch an output file |
| `GET` | `/queue` | Current queue state |
| `POST` | `/interrupt` | Cancel the running job |
| `WS` | `/ws?clientId=` | Live progress events |

---

## Special Thanks

Warm thanks to the community members whose bug reports and feature ideas helped improve MiniMax H3 Studio:

- sikoraentertainment
- Boloschniposa
- diamond204a
- anth7777
- mangpepe1945-stack

Your feedback on video continuation, file selection, queue control, LoRAs, scene workflow, translations, and rendering reliability directly shaped these updates.

---

## License

The model is covered by the [MiniMax H3 Community License](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE). Review it before commercial use. ComfyUI is GPL-3.0.

### Reusing library assets

When JSON, AI Director, or a new asset card introduces a name matching a saved library asset of the same kind (character, creature, location, or vehicle), Studio links the saved images to the film instead of generating it again. Matching ignores capitalization and surrounding/repeated whitespace; partial names do not match. Existing film cards remain authoritative. Use **Regenerate characters** or the card regeneration action to create fresh images when wanted. Removing a film image does not automatically restore it from the library.

### RefMod and automatic speed presets

The **RefMod** switch in Settings, Scene, and Director is shared and saved on this machine. It applies to newly queued reference videos. Off keeps the ordinary native encoder. On uses the SKEBA cached reference encoder, preserves reference order and keyframe guides, and saves full visual RefMods under `app/models/refmods/h3-studio`. Audio references keep their existing routing. Text-only clips and asset-image generation do not use RefMod. This is reference encoding, not LoRA training or an identity guarantee.

Speed LoRAs apply their compatible step/sampler presets automatically in both Scene and Director. Select one speed adapter at a time; character and style adapters may accompany it within the existing three-adapter limit. LightX2V FL2V/Ref2V companion adapters are selected according to the actual generation graph. A missing companion produces an explicit download error. Existing speed files are reused.

HyperFlow is shown with the speed LoRAs, but uses its dedicated `ApplyHyperFlowH3` patch, Euler sampler and trained sigma grid. Its pruned-base curve fit is experimental and checkpoint-dependent; this is not the full unpruned release. Converted weights live in `app/models/hyperflow` and can be removed through model storage.

Install the optional nodes with **Film tools**; Install/Update also provisions them. Restart Studio after installation. No ComfyUI core files are modified by these patches.

API: `GET /api/h3-enhancements` returns `refmod_enabled`, `refmod_ready`, `hyperflow_ready`; `POST /api/h3-enhancements` accepts `{"refmod_enabled": true}` (or false). Queueing snapshots the switch, so later toggles do not alter jobs already queued.

### Optional Spectrum acceleration

Settings → Video engine turns Sage, Spectrum, and Sol-Attn on unless a saved setting turned one off. If the Spectrum node or the SageAttention package is missing, the next start downloads it. Sol-Attn ships inside ComfyUI and falls back to dense attention on unsupported GPUs. See [setup, local API and comparison notes](docs/spectrum-acceleration.md).

### Protected Continuum decoding

For persistent pre-VAE checkpoints and disk-backed Continuum decoding, see
[decode recovery](docs/decode-recovery.md). No sampling or quality preset changes
are required.

## Sponsors

Enjoying H3 Studio? [Buy Erdin a coffee](https://buymeacoffee.com/erdindev) to support ongoing development, bug fixes, and new features.

**Diamond204a** — our first sponsor, with **$25** in support. Their feedback also helps improve H3 Studio. Thank you!

**Robert Schock** and **John Carstarphen** — thank you for supporting H3 Studio.
