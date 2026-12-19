# fintwin-game (add-on app, separate from the three core pillars)

A 3D game world of the financial ecosystem driven by the twin. Novices learn finance, socio-economics and regtech;
specialists probe and test. Tap anything to go one layer deeper.

Layers: world -> country -> bank -> account -> transaction -> message (ISO 20022 / MT) -> scheme (typology, red flags).

* `engine/` game-engine API. Read-only joins over a twin release folder (real twin data, nothing invented).
  Run: `cd engine && PYTHONPATH=. python -m fintwin_game.server ../../twin/releases/v0.1-tiny` (port 8810).
  Endpoints: `/game/world`, `/game/country/{ISO2}`, `/game/bank/{id}`, `/game/account/{id}`, `/game/txn/{id}`.
* Client: Unity desktop app (chosen by the user), `unity/FintwinGame` (3D URP, Unity 6000.7.1f1), consumes the engine API at http://127.0.0.1:8810 (override with env `FINTWIN_API`).
  Slice 1: 3D globe (one marker per country, sized by accounts, hubs orange), orbit/zoom, click -> country -> bank -> account -> transaction
  (rail, ISO 20022 / MT message text, scheme red flags), breadcrumb bar to go back. Open `unity/FintwinGame` in the Editor and press Play with the engine running.
  Verification only: env `FINTWIN_TOUR=ISO/BANK/ACCOUNT/TXN` + `FINTWIN_SHOTS=dir` auto-walks the drill-down and saves screenshots (see `docs/slice1-shots/`).
  Known gaps: no coastline/terrain on the globe yet (only graticule + pins), no lesson links.
* Learning content: user's regtech knowledge base (~/fin1/regtech-knowledge-base), not yet imported.
* Rule: `twin/` is untouched; new data needs are requested from the twin thread.

Known gaps in the twin's release for the game: payment rails exist for 57% of transactions (the rest are cash/card),
messages for ~321 txns only, no 3D geometry, no lesson links yet.
