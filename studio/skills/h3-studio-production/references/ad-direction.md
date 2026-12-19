# Ad, product demo, and cinematic film direction

Read this before planning a cinematic short, an advertisement, or a product demonstration in Director, Scene, or Cinema. Shot language still follows [cinematography.md](cinematography.md) and [shot-coverage.md](shot-coverage.md). When [film-direction.md](film-direction.md) is present, use it for performance, reveal timing, and continuous versus cut staging. This file chooses what the seconds are for. It does not add Studio fields, authorize a render, or replace the H3 prompt guide.

This file is for an assistant that can open local files. The in-app Director and Cinema planner do not open it. Their short rules for `ad`, `product_demo`, and `short_film` are written in `studio/prompts/director_system.md` and in the Cinema planner system text.

These rules were adapted for MiniMax H3 from motion-design practice: start in action, prove one claim with one connected example, cut on a visible change, and hold the result long enough to read. H3 generates picture and local sound. It does not typeset, composite layers, or mix a score. On-screen words, logos, and CTA cards stay short, quoted, and checked after the render. If exact lettering is required, plan a later Labels or edit pass.

Use the duration, clip length, and purpose the user or Studio already chose. A 15-second suggestion is only a starting point when the user gave no duration.

## What makes a clip cinematic here

A cinematic clip shows one readable change. The camera, the body, and the place all report that change. A slow drift, a locked stare, or a pretty empty room with no new fact is not a beat.

Before writing shots:

1. Name the final frame first: what the viewer should be able to say after the last second.
2. Keep one fact hidden until the shot that earns it.
3. Give the first two seconds a change that belongs to this subject, not a generic establishing wait.
4. Cut when a new fact appears, or when the current action has finished and a hold would add nothing.
5. Match action across a cut: phase, direction, and the hand or prop that carries the motion.
6. Hold the result. A product, a face, or a finished action needs a short still read after the change.
7. Put local sound on the visible contact. Do not write a score into the H3 prompt.

Review the plan at normal speed. Mark any second whose only event is camera drift, a repeated gesture, or a line that restates the picture. Shorten that second, cut earlier, or give it a visible consequence.

## Shared film clock

Solve the story on one clock, then split it into the clip lengths Studio already selected. A new camera setup is a new `cut` / `t2v` shot. The same shot rolling on is `continue`. Every clip still needs the five coverage lines and one local-second row per second.

Do not load one clip with the whole spot. One clip carries one main event: the product is recognized, one use is shown, one result is held, or one reaction lands.

## Advertisement (`ad`)

An ad makes one case. A viewer with the sound off should be able to repeat that case. A viewer with the sound on should hear the contacts that prove it.

Order, compressed to the shot count:

1. **Open on the subject.** The product, the person using it, or the problem the product changes is visible in the first two seconds. Do not spend the opening on an anonymous landscape unless that place is the offer.
2. **Show the useful change.** One connected example: starting state, the action, the visible result. Carry the same object through the change.
3. **Give the change a second consequence** only if the duration allows a new fact, not a restaging of the same shot.
4. **End on the held result.** The product is clear, the change is finished, and the last frame can sit still.

Rules:

- Keep the same product identity: shape, color, material, and any mark the user supplied. Do not invent a brand name, a price, a rating, or a claim the user did not give.
- Prefer a real use over a lifestyle montage. A hand, a switch, a pour, a fold, or a fit is the proof.
- Place the product off-center unless the user asked for a centered pack shot. A clean hero frame can be the last shot.
- Write at most one short spoken line per clip, inside `<d>[Lang]…</d>`, and only when the user asked for speech or a tagline.
- If the user wants words on screen, quote them exactly, keep them to a few words, and hold them still. Check the render. H3 can misspell.
- Diegetic sound only: the click, the pour, the fabric, the room. No BGM in the H3 prompt.

## Product demonstration (`product_demo`)

A demo shows how the thing works. The product leads. Scenery stays supporting.

Order:

1. **Recognize.** The whole product, or the part the user will touch, is readable immediately.
2. **Start state.** Show the control, the opening, the material, or the screen the action begins from.
3. **One operation.** One hand or tool does one operation. The camera move answers that operation: a slow push-in, a short orbit that reveals the working side, or a locked close view.
4. **Result.** The changed state stays in frame long enough to read. The next shot starts from that state.
5. **Use or repeat.** If the duration allows, show the result in use, or the same operation on the harder case.

Rules:

- One mechanism or one user task per shot. Do not jump from unboxing to a finished lifestyle scene inside one clip.
- Keep scale honest. A macro of a button follows a view where the button's place on the product was already clear.
- If the product has a reference image, lock shape and color from that image. Do not redesign it between shots.
- Screen content, if any, is described as a visible state change, not as a paragraph of UI copy.
- Same audio rule as an ad: local contact sound, no score in the prompt.

## Cinematic short film

For `short_film`, keep the existing coverage and film-direction rules, and add the pacing checks above. Open on a specific action or a specific withheld fact. Let each cut deliver new information, a reaction, or a changed place. End the shot on a readable state the next shot can inherit.

Trailer, social, intro, and outro can borrow the same pacing: first seconds carry a change, the middle proves it, the end holds. They do not automatically become an ad.

## Review after a render

Watch the clip. Check that the product or subject is recognizable, the action has a start and a result, the last frame matches the planned hold, and no unrequested text or logo appeared. Listen for the contact sound. If lettering is wrong, keep the picture and repair the words in a later pass rather than claiming the render is exact.
