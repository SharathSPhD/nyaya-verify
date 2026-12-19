# Fintwin game: iteration log

Each iteration: build, play-test with real mouse/keys (computer use), independent critique from a fresh reviewer who sees only screenshots plus a one-paragraph description, fix the worst issues.

## Fullscreen / input regression checklist (run every iteration, real input, built player)

- [ ] Click a globe pin -> district opens (log: `FINTWIN_INPUT mouse-down overUi=False`, `NAV`)
- [ ] Click a bank building -> lobby; click a terminal -> lane; click a packet -> hops
- [ ] Esc and Backspace go back one level at every depth; H goes home
- [ ] `< BACK` and `HOME` buttons work at every depth
- [ ] F toggles windowed <-> maximized window and back, repeatedly, without losing input (`FINTWIN_FULL` log)
- [ ] Mouse still works after each F toggle
- [ ] A starts the scripted agent; any mouse press takes over; Space pauses; Esc stops
- [ ] FLAG / CLEAR via click and via keys 1 / 2; verdict banner shows; NEXT PACKET works
- [ ] Player.log has no `Exception` / `error` lines

## Iteration 1 (baseline: rebuilt real game)

Verified with real input: all of the above, except repeated-F stress (2 toggles tried). Recording: `demo-click-through-and-autoplay.mp4`. Screenshots: `slice3-shots/`.
Autoplay on a real laundering case: 2/3 packets right (heuristic only, observable clues only).
Independent critique (screenshots only): polish 3, clarity 4, game feel 2, learnability 4.
Worst issues: (1) overlapping labels/banner, (2) placeholder primitives as art, (3) data-table side panel, (4) no juice on verdict/motion, (5) OS chrome + clipped LEARN button (the clipping was my screenshot crop, not the game).
Fixed in iteration 1b: label collision avoidance + lobby sign tag removed (it sat under the quest banner); verdict now flashes green/red with camera shake on a miss; hash row removed from the envelope.
Open: real art (coins, characters), icon-first panels, sound, true kiosk fullscreen.
