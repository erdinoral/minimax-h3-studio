# References and continuity

## Reference preparation

Inspect supplied images before using them. Confirm identity, costume, proportions, important props and environment. If two pictures disagree, resolve the discrepancy instead of silently mixing costumes or vehicle versions. Prefer one clear opening composition over a collage for first-frame generation.

Build a small asset record for each character: exact card name, visible appearance, costume, carried objects and reference files with their roles. Extra views can clarify appearance, but do not invent unseen details or promise full-angle reconstruction. A generated reference must be reviewed before it anchors a long sequence.

Preserve the actual upload order. If the backend prepends a parent frame, Picture indices shift. Use the server's reference manifest or graph to verify the final order; do not reuse indices copied from another shot. Include only subjects visible in the current section, so attributes do not transfer between characters.

## Director grouping

Treat a new-video shot as a root. Following continuation shots belong to that root until the next new-video shot starts a different group. Keep section prompts in chronological order and preserve parent IDs. Selecting Continuum without transferring the individual section prompts is not enough.

Before committing an existing Director project, inspect its current film and shot IDs. Preserve unrelated films, assets and edits. Fetch `/openapi.json` and the relevant project payload before using a version-specific Director mutation endpoint. The generic client deliberately does not rewrite an entire Director board.

## Continuation methods

- A last-frame continuation anchors the visual state at the boundary but provides little motion history.
- Ref2VA can combine character/environment references with a starting frame; references do not guarantee an exact opening or perfect identity retention on their own.
- Native Continuum carries a recorded continuation state and context into later sections. It is not equivalent to feeding every frame of the whole previous film. Saved state can depend on model, graph, dimensions and installed plugin version.

Do not silently substitute one method for another. Check backend capability and the parent state. If a section requires an unrelated camera cut or introduces a character absent from the previous frame, consider a new rooted shot using that character's reference rather than forcing a continuation.

## Review gate

Compare the parent's ending to the child's opening and later frames. Check character ownership of costumes/props, screen direction, body parts, camera position, geography and actual story progress. Repeated opening actions are a failed continuation even if faces match.

Keep rejected attempts and record why they failed. Render one next section after resolving a bad anchor; do not propagate a visibly broken identity through the rest of a film. Set a retry limit suited to the user's budget and time instead of running endless unattended attempts.

For a loop, inspect the final-to-first boundary in playback. Reverse/ping-pong editing and a naturally closed motion loop are different results; identify which was used.
