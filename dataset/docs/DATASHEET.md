# Datasheet for finsynth v0.1 (Gebru et al. format, condensed)

**Motivation.** Open, safely shareable data to benchmark fincrime detection and, specifically, verification of agent outputs (screening, AML, fraud) with exact ground truth. Created by the Pramana Fincrime project.

**Composition.** Fully synthetic. Per release: AML customers/accounts/transactions with six laundering typologies and four benign look-alike types; screening watchlist/customers/alerts with variant-name true matches and namesake false positives; card fraud with three scenarios and two legitimate look-alikes; agent-output records with controls and seeded faults (schema in SCHEMA.md). Sizes: tiny/small/medium/large (see `quality_report.json` for exact counts of each release). Illicit prevalence is deliberately enriched (≈5% of AML transactions in `small`).

**Collection process.** Deterministic simulation from `(size, seed)`; no real data, no web scraping, no LLM in v0.1. Names are composed from invented syllables; identifiers use reserved/invalid ranges.

**Labelling.** By construction (generator knows which transactions belong to which scheme). Agent-output faults are applied to typed claims, then text is rendered from the claims. An independent oracle recomputes every checkable claim from raw tables; releases require zero oracle/label disagreements. No human labelling yet.

**Preprocessing.** None beyond generation.

**Uses.** Benchmarking monitoring rules and models, verifier/judge evaluation, regression tests, teaching. **Not for:** estimating real-world detection rates, training production models without production validation, or any attempt to identify real persons.

**Known limitations.** Clean typologies (rule baselines reach 96–100% recall), enriched prevalence, single currency, grammar-based narratives, no demographic/fairness attributes, country tiers are configuration not risk assertions, fraud agent outputs not yet included, no seasonality or real geography.

**Held-out status.** Extra seeds and evasion variants from this generator are unseen, not independent; see the last section of SCHEMA.md.

**Distribution.** GitHub (`dataset/`), generated files shipped with MANIFEST.json sha256. Data CC BY 4.0, code MIT.

**Maintenance.** Versioned by schema and generator version; breaking schema changes bump the schema version. Contact: repository issues.

**Governance.** See GOVERNANCE.md.
