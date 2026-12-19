# Roadmap

v0.1 (this release): generator, three domains, 12+4 seeded fault classes, independent oracle, datasheet, governance mapping.

Requested by the verification research thread, not yet built (honest gaps):
1. **Free-text analyst narratives.** v0.1 narratives are grammar-rendered (3 registers). Plan: one batched `claude -p` paraphrase pass run on the Spark, opt-in, output flagged `narrative_source=llm` and EU AI Act Art. 50 style provenance metadata; gold claims unchanged so labels stay valid.
2. **Independently labelled subset.** The oracle is code-independent of the verifier but shares the generator's ground truth. Plan: a small human-reviewed sample (needs a reviewer; process in DATASHEET).
3. **Long messy policy documents** with the rules they compile to (v0.2).
4. **Outcome history with planted upadhi rules** (v0.2).
5. Evasion levels (noise, partial typologies, adversarial structuring), realistic illicit prevalence profile, multi-currency, entity resolution noise, SAR text for fraud outputs.
6. 190+ independent templates per class: currently each fault class is parameterised by random draws over one operator, not 190 distinct templates. Counting "independent templates" needs the verifier thread's definition.
