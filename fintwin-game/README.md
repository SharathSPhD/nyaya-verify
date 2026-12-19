# fintwin-game (add-on app, separate from the three core pillars)

A 3D game world of the financial ecosystem driven by the twin. Novices learn finance, socio-economics and regtech;
specialists probe and test. Tap anything to go one layer deeper.

Layers: world -> country -> bank -> account -> transaction -> message (ISO 20022 / MT) -> scheme (typology, red flags).

* `engine/` game-engine API. Read-only joins over a twin release folder (real twin data, nothing invented).
  Run: `cd engine && PYTHONPATH=. python -m fintwin_game.server ../../twin/releases/v0.1-tiny` (port 8810).
  Endpoints: `/game/world`, `/game/country/{ISO2}`, `/game/bank/{id}`, `/game/account/{id}`, `/game/txn/{id}`.
* Client: Unity desktop app (chosen by the user), consumes the engine API. Not started yet.
* Learning content: user's regtech knowledge base (~/fin1/regtech-knowledge-base), not yet imported.
* Rule: `twin/` is untouched; new data needs are requested from the twin thread.

Known gaps in the twin's release for the game: payment rails exist for 57% of transactions (the rest are cash/card),
messages for ~321 txns only, no 3D geometry, no lesson links yet.
