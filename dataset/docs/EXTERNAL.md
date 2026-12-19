# Independent evaluation on external data (SAML-D, AMLworld)

Tool: `finsynth-external saml-d SAML-D.csv --out DIR` and `finsynth-external amlworld HI-Small_Trans.csv --patterns HI-Small_Patterns.txt --out DIR` (stdlib only).
Output: `DIR/transactions.csv` in the finsynth ledger schema **with no labels**, `DIR/labels/transactions_labels.csv` and `DIR/labels/account_labels.csv` (account is positive if it appears on either side of any laundering transaction; typology set per account), `DIR/SOURCE.json`.

## Conditions for a result to be called independent (from the review of issues 74, 75 and 93)
1. Commit the frozen rules and thresholds **before** the run; record the commit hash with the results.
2. Report pre-fix numbers as the headline; anything tuned after seeing the run is development.
3. Rules scan the **unlabelled ledger** (graph and windows computed from `transactions.csv`), then are scored against `labels/`. Do not group by gold scheme id (SAML-D has none; the AMLworld patterns file is used only to write labels).
4. Add a threshold sensitivity check of plus and minus 25%, reporting recall and false alarms.
5. State prior exposure: the regtech thread has already seen SAML-D results, so SAML-D is not blind for that thread's work; AMLworld has not been used.
6. The Mesa-docked ABM twin is a validation artefact, not an independent source: it shares the scripted typology templates.

## Licences
SAML-D is CC BY-NC-SA 4.0 and AMLworld is CDLA-Sharing-1.0. Convert and score locally; never commit converted ledgers or labels, and do not ship them in releases. The HuggingFace mirror `LordNR/AMLGraphX-SAML-D` repackages SAML-D under the original licence.

## Verified
SAML-D loader run on the real file (via that mirror): 9,504,852 transactions, 9,873 laundering (0.10%), 855,460 accounts, 7,902 laundering accounts; about 76 s on one core. Typology mapping: Structuring, Smurfing, Fan_In, Fan_Out, Layered_Fan_Out, Cycle, Deposit-Send and Over-Invoicing map to finsynth names; Behavioural_Change_1/2, Bipartite, Stacked Bipartite, Cash_Withdrawal, Gather-Scatter, Scatter-Gather, Layered_Fan_In and Single_large keep a `saml:` prefix. Caveats: SAML-D "Fan_In" and "Smurfing" both map to smurfing_fan_in; its 11 Normal_* types are kept as `decoy_type` for false-alarm analysis. **The AMLworld loader is tested only on a hand-written fixture, not on the real files**; check the pattern-file parse on the first real run.
