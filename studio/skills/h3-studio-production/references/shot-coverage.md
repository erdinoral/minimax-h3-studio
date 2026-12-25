# Shot coverage

For cinematic coverage vary height, scale and viewpoint between shots. Avoid repeated frontal or static framing. Motivate each move, hold and cut by a clue, action or reaction. For three distinct setups in ONE Director generation use three t2v rows in one chapter, explicit motivated cuts on rows 2 and 3, matching axis and action. Verify continuum_grouping=chapter and capacity >=3 at submission. Do not impose cuts on a requested uninterrupted take or use continue to fake a cut.

Mandatory causality check. Establish why the character is here and what changes now. Tie every movement, sound and reaction to a perceptible cue, prior action or established world rule. Show trigger, action, physical consequence and response in timed beats across cuts and Continuum. Motivate camera moves by what they reveal. A hidden cause needs a clue and payoff. Trace the chain backwards before delivery and remove or repair unsupported actions.

Read this before writing a camera angle, more than one setup, or a shot list. The same five lines apply in both places: a normal Scene or generate prompt, and a Continuum section when that mode is already on. Framing terms stay in [cinematography.md](cinematography.md). Field order stays in [prompt-design.md](prompt-design.md). This file does not add Studio fields, authorize a render, or cancel a queue.

Any assistant writing these shots reads this file before the prompt. Do not invent a second camera-coverage rule.

## Director

The in-app Director reads this rule from `studio/prompts/director_system.md` on every turn. Each Director shot is one `h3Prompt`. The five lines go in that shot. A new angle is the next cut, not a second setup inside the same prompt. A continue row keeps the same move and starts from the previous end frame.

## Where it goes

**Normal üretim.** One prompt. The shared facts are written once at the top. Each shot is a numbered block inside `integrated_multimodal_description`, with its own start and end time. The times fit the duration chosen for that generate: 2, 3, 4, 5, 6, 8, 10, or 15 seconds. A story longer than that duration becomes the next normal prompt, beginning from the previous shot's end state.

**Continuum.** Use it when that mode is already on, or when the user asked to extend one continuous shot. Each section is one shot and uses the same five lines. The next section begins from the previous end frame and does not replay the action. Do not paste the whole shot list into a single section.

## Shared once

At the top, once: who is who, wardrobe, place, light, screen direction, and what must stay (damage, props, left-right). Later shots only record what changed.

## Five lines in every shot

1. **Viewpoint.** Height, side, and lens feel. Name where the camera is standing.
2. **Screen position.** The subject sits on the left third or the right third. The subject is not centered.
3. **Seconds.** One main event, written in time order inside the shot. Each step states the body movement, the camera angle and the camera move, the environment state, and the character state.
4. **Camera reaction.** The move answers that action. A jolt has a cause. A recovery finds a face, a hand, or an object. One dominant move. Do not ask for a locked camera and an orbit together.
5. **End frame.** Where the bodies, props, camera, environment, and character state stop. The next shot starts there.

### What each second must carry

- **Movement.** What the body, hand, or object does at that moment, and in which direction.
- **Camera.** The angle and the move, separately. Where the camera stands, then how it pushes, whips, shakes, or holds.
- **Environment.** Light, weather, dust, debris, and what the place does. Carry a change forward. Do not reset the room.
- **Character state.** Position, posture, gaze, wardrobe, and damage. A bruise, blood, or dropped prop stays until a later second changes it.

Alternate scale from shot to shot: wide, close, low, high. The cinematic result is that sequence, not the word "cinematic".

#### Film için zorunlu saniye dökümü

Film, storyboard, çekim listesi ve üretim promptunda yukarıdaki üçüncü maddeyi her saniye için ayrı bir zaman satırıyla aç. Tek plan, hareketsiz bekleme, kararma ve sessizlik de buna dahil. Beş saniyelik planda 0–1, 1–2, 2–3, 3–4, 4–5 yaz. Bir saniye bir kesme veya ayrı üretim anlamına gelmez.

- Film çizelgesinde mutlak zamanı, sahne ve plan numarasını tut. Promptta o klibin yerel saatini kullan. Kesme saniye içine düşerse satırı kesme anında böl. Son kesirli süreyi tam bitişte kapat.
- Her satırda kimin nerede olduğu, beden ve el hareketi, bakış ve mimik, nesne teması, kadraj, kamera açısı ve hareketi, netlik, ışık ve çevre, duyulan ses ve bitiş durumu açık olsun. Sabitleri başlıkta tanımla ve satırda neyin korunduğunu kısaca belirt. Boşluğu “devam eder” ile geçme.
- Sebebi ve görünür sonucu zamanla eşleştir. Ağırlık, ivme ve temas yönünü tarif et. Eşzamanlı tepkileri aynı aralığa koy. Her açı değişimine zaman ve anlatı gerekçesi ver. Beklemede yeni olay uydurma.
- Onaylı repliğin girişini, duraklamasını ve çıkışını, ortamı, efektin kaynağını, müziği veya sessizliği aynı saatle eşleştir. H3'e aktarırken modelin mevcut alanlarına dağıt. Yeni JSON alanı ekleme.
- Her plan sonunda kimlik, kıyafet, hasar, nesnenin hangi elde olduğu, ekran yönü, ışık ve ses durumunu sonraki başlangıçla karşılaştır. Devamda hareketi tekrarlama. Yeni açıya geçerken aksı koru.
- Teslimden önce ilk başlangıç sıfır, her bitiş sonraki başlangıca eşit, son bitiş hedef süre olmalı. Bir saniyeden uzun satır, atlama, çakışma veya eksik betimleme varsa düzelt. Üretimden sonra görüntü ve sesi aynı çizelgeyle karşılaştır. Zaman kodları modelin birebir uyacağını garanti etmez.

Örnek tek plan, 2 sn. Gece, koridorda kadın sol üçte, sağ elinde anahtar. Konuşma ve müzik yok.

- 0–1 sn | Kadın sağdaki kilide bakar, kaşları çatılır. Sağ bileği yükselir, anahtarın ucu yuvaya değer. Bel hizasında soldan üç çeyrek yakın plan sabit, netlik uçta. Sarı duvar ışığı sabit, elin gölgesi kapıda yükselir. Alçak uğultunun üstünde tek metal tıkırtısı.
- 1–2 sn | Kadın solda, gözleri kilitte, çenesi gevşer. Sağ başparmağı anahtarı sonuna kadar iter, henüz çevirmez. Aynı yakın açı sabit, kilit net. Sarı ışık korunur, gölge durur. Kısa sürtünme diner, uğultu kalır. Kapı kapalı, sağ el anahtarda.

## The word Cinematic

`Live-action, cinematic` is a style line. It does not choose an angle.

When the angle or camera slot is only the word `Cinematic`, replace it with one sentence from the library below before the prompt is sent. The next shot in the same prompt uses a different sentence. Do not send the bare word to H3.

The installed resolver in `studio/lib/cinema.py` (`CINEMATIC_VIEWPOINTS`) draws one of these when a single prompt contains only that word. A shot list writes the chosen sentence on each shot so the angles stay distinct:

- three-quarter from the subject's front-left, camera just below the eye line, subject on the left third, a soft foreground edge, never a flat side-on profile
- three-quarter from the subject's front-right, camera slightly above the eye line, subject on the right third, a near object framing one edge
- over the near shoulder, the far face readable across the frame, shallow depth, camera close but not in a flat profile
- low three-quarter at chest height, looking slightly up, space visible behind the subject, never square to a wall
- gentle high angle looking along the room, subject off-center, the floor and nearby props giving depth
- through a doorway or foreground edge, camera just off the axis, subject in the middle distance
- close three-quarter with a longer-lens feel, eyes sharp, background soft, camera a little beside the nose
- wide three-quarter from a corner, looking along the depth of the space, subject not centered on a flat wall

Skip a library sentence that hides a subject the shot must keep, such as a close-up when both full bodies must stay in frame. Pick the nearest library sentence that still shows them, and say so in the viewpoint line.

## Prompt shape

Use the official three blocks. Put the header and the numbered shots in `integrated_multimodal_description`. Keep sound in `overall_soundscape` and score in `non_diegetic_music`. Shot times are pacing inside the selected duration, not animation keyframes. A written 2.39:1 line does not change the aspect chosen in the generate controls.

After a render, check the frame for the named side, the off-center placement, the single action, and the end state. A prompt that names them is not proof the clip did them.
