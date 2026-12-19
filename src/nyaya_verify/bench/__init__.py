"""ML benchmark harness: established algorithms on one leak-free edge-classification protocol, twin and external data.

Protocol follows the AMLworld paper (Altman et al., NeurIPS 2023): classify each transaction (edge) as laundering,
temporal 60/20/20 split, minority-class F1 as the headline metric. Thresholds are frozen on validation; external data
(SAML-D) is only ever used for evaluation of models frozen on twin data, or as its own in-domain time-split benchmark.
"""
