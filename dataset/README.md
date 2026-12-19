# finsynth: open synthetic financial-crime data

Generator and published dataset for **sanctions/PEP screening, AML transaction monitoring and card/account fraud**, with
ground-truth labels, planted typologies, benign look-alike decoys, and **seeded faults in agent outputs** (investigator/LLM-agent
dispositions and narratives) that a verifier can be scored against. Stdlib-only Python, deterministic from `(size, seed)`.

- **Code:** MIT (`LICENSE`). **Data:** CC BY 4.0 (`LICENSE-DATA.txt`). No real person, account or institution is modelled.
- Not a substitute for production data. Read `docs/DATASHEET.md` (limits) before drawing conclusions.

```bash
pip install -e dataset
finsynth --size small --seed 7 --out out/v0.1-small      # tiny | small | medium | large
```

Outputs (schema in `docs/SCHEMA.md`): `aml/`, `screening/`, `fraud/`, `agent_outputs/`, `quality_report.json`, `MANIFEST.json` (sha256).

Docs: `docs/RESEARCH.md` (landscape, generation and evaluation methods), `docs/GOVERNANCE.md` (GDPR, EU AI Act, NIST, banking mapping),
`docs/DATASHEET.md` (datasheet / data card), `docs/SCHEMA.md`, `docs/ROADMAP.md`.
