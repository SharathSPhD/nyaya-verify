# lessons
`build_lessons.py` generates `unity/FintwinGame/Assets/StreamingAssets/lessons.json` from `~/fin1/regtech-knowledge-base`.
Cards are KB glossary entries (plain / business / technical) or single lesson paragraphs, quoted verbatim, each citing its module.
The only editorial content is the MAP in the script (which KB entry attaches to which game concept: level, red flag, typology, rail, message type).
A concept with no suitable KB entry shows "no lesson in the knowledge base yet" in the game rather than invented text.

KB files used: `content/m01.json` … `m08.json`, `m11.json` for cards (glossary for the Glossary panel comes from all of `m01`–`m14`).
Lessons quoted: m04-l05, m05-l03, m06-l02, m06-l03, m08-l05.
Re-run after the KB changes: `python3 lessons/build_lessons.py [KB_DIR]`.
