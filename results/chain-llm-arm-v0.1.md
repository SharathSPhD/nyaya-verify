# LLM agent arm on the ABM twin (24 schemes: 12 laundering + 12 decoys)

Agent: Claude via batched `claude -p`; plain arm sees the case facts, regtech arm also sees RT-* evidence. Verifier: Nyaya with per-typology rules, ledger facts as evidence.

| arm | decision acc | typology acc (laundering) | wrong decisions | wrong flagged | right decisions | right but flagged | verdicts |
|---|---|---|---|---|---|---|---|
| plain | 16/24 | 5/12 | 8 | 8 | 16 | 4 | {'escalate': 8, 'accept': 12, 'repair': 4} |
| regtech | 17/24 | 5/12 | 7 | 7 | 17 | 2 | {'escalate': 7, 'accept': 15, 'repair': 2} |

Per-scheme (gold typology, agent typology, disposition, verdict):

**plain**

| scheme | gold | agent typ | disp | verdict |
|---|---|---|---|---|
| S00096 | trade_over_invoicing | none | close_alert | escalate |
| S00172 | none | cycle | file_sar | escalate |
| S00041 | structuring | structuring | file_sar | accept |
| S00064 | cycle | cycle | file_sar | accept |
| S00120 | cash_commingling | structuring | file_sar | repair |
| S00014 | cycle | cycle | file_sar | accept |
| S00066 | trade_over_invoicing | none | close_alert | escalate |
| S00268 | none | smurfing_fan_in | file_sar | escalate |
| S00195 | none | none | close_alert | accept |
| S00029 | sanctions_evasion | rapid_pass_through | file_sar | repair |
| S00215 | none | none | close_alert | accept |
| S00289 | none | smurfing_fan_in | file_sar | escalate |
| S00167 | shell_layering | shell_layering | file_sar | accept |
| S00308 | none | none | close_alert | accept |
| S00232 | none | fan_out_layering | file_sar | escalate |
| S00160 | cash_commingling | structuring | file_sar | repair |
| S00315 | none | none | close_alert | accept |
| S00240 | none | smurfing_fan_in | file_sar | escalate |
| S00266 | none | none | close_alert | accept |
| S00273 | none | none | close_alert | accept |
| S00224 | none | none | close_alert | accept |
| S00136 | trade_over_invoicing | none | close_alert | escalate |
| S00092 | smurfing_fan_in | smurfing_fan_in | file_sar | accept |
| S00008 | mule_app_scam | rapid_pass_through | file_sar | repair |

**regtech**

| scheme | gold | agent typ | disp | verdict |
|---|---|---|---|---|
| S00096 | trade_over_invoicing | none | close_alert | escalate |
| S00172 | none | none | close_alert | accept |
| S00041 | structuring | structuring | file_sar | accept |
| S00064 | cycle | cycle | file_sar | accept |
| S00120 | cash_commingling | none | close_alert | escalate |
| S00014 | cycle | cycle | file_sar | accept |
| S00066 | trade_over_invoicing | none | close_alert | escalate |
| S00268 | none | smurfing_fan_in | file_sar | escalate |
| S00195 | none | none | close_alert | accept |
| S00029 | sanctions_evasion | rapid_pass_through | file_sar | repair |
| S00215 | none | none | close_alert | accept |
| S00289 | none | none | close_alert | accept |
| S00167 | shell_layering | rapid_pass_through | file_sar | repair |
| S00308 | none | none | close_alert | accept |
| S00232 | none | none | close_alert | accept |
| S00160 | cash_commingling | none | close_alert | escalate |
| S00315 | none | none | close_alert | accept |
| S00240 | none | smurfing_fan_in | file_sar | escalate |
| S00266 | none | none | close_alert | accept |
| S00273 | none | none | close_alert | accept |
| S00224 | none | none | close_alert | accept |
| S00136 | trade_over_invoicing | none | close_alert | escalate |
| S00092 | smurfing_fan_in | smurfing_fan_in | file_sar | accept |
| S00008 | mule_app_scam | mule_app_scam | file_sar | accept |
