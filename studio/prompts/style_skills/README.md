# MiniMax H3 style skills (Studio port)

Official source: https://github.com/MiniMax-AI/MiniMax-H3/tree/main/skills

## What we take

| Official skill | Studio look preset | Notes |
|---|---|---|
| `h3-prompt-writing` | (always on) | Synced into `../h3_skill/` — drives Director prompt structure |
| `minimalist-product-ad-generator` | `mm_product_ad` | Visual + camera lock only |
| `3d-animation-short-generator` | `mm_3d_anim` | Pixar-like 3D lock |
| `papercraft-stop-motion-explainer` | `mm_papercraft` | Paper diorama / stop-motion |
| `brand-promo-video-generator` | `mm_brand_promo` | Promo / CTA pacing |
| `music-video-subtitle-generator` | `mm_mv_lyrics` | MV + lyric energy (silent bed) |
| `co-op-game-intro-generator` | `mm_coop_game` | Game menu / intro |
| `paper-collage-explainer-generator` | `mm_paper_collage` | Halftone collage |
| `handdrawn-live-video-generator` | `mm_handdrawn_live` | Hand-drawn + live-action fusion |

## What we do **not** take

The eight style skills call MiniMax Hub canvas tools (`hub_generate_video`, choice cards, etc.). Those tools are **not** available in Pinokio Studio. We keep the upstream `SKILL.md` files here as reference and distill portable **style locks** into `lib/cinema.py` → `SETUP_HINTS["look"]` and cinema Look presets in the UI.

## Prompt Writing Skill

Yes — we use it. Path: `studio/prompts/h3_skill/` (`SKILL.md`, `base-en.txt`, `ref-en.txt`). Director `system_prompt()` injects it on every chat. Refresh from upstream:

```bash
# from repo root
curl -L -o studio/prompts/h3_skill/SKILL.md https://raw.githubusercontent.com/MiniMax-AI/MiniMax-H3/main/skills/h3-prompt-writing/SKILL.md
curl -L -o studio/prompts/h3_skill/base-en.txt https://raw.githubusercontent.com/MiniMax-AI/MiniMax-H3/main/skills/h3-prompt-writing/references/base-en.txt
curl -L -o studio/prompts/h3_skill/ref-en.txt https://raw.githubusercontent.com/MiniMax-AI/MiniMax-H3/main/skills/h3-prompt-writing/references/ref-en.txt
```
