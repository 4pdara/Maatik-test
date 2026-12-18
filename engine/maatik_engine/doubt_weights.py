"""Parameters of the combined doubt score (maatik_engine/doubt.py). Fitted on 30.11.2026 by
engine/experiments/doubt_signals (see docs/research/doubt-signals-2026-11.md). A Python file, not
JSON, so that it ships with the package to Modal (only .py files are copied)."""
# 13.12.2026: re-fitted on the approved lines of all manuscripts (see fitted_on).

WEIGHTS = {
    "features": [
        "1-conf",
        "-lm",
        "-lm_min",
        "-log1p(lexicon count)",
        "not in lexicon",
        "lm pieces",
        "length"
    ],
    "mean": [
        0.104638,
        8.903748,
        9.574719,
        -7.678838,
        0.145056,
        1.345954,
        4.044343
    ],
    "std": [
        0.106752,
        5.553363,
        6.203801,
        4.817052,
        0.352158,
        0.582408,
        1.436881
    ],
    "coef": [
        0.619928,
        0.832353,
        0.764852,
        1.488635,
        0.865846,
        0.284735,
        -1.567157
    ],
    "intercept": -0.096855,
    "disagree": 0.9931,
    "high": 3.5405,
    "check": -0.0032,
    "fitted_on": "13.12.2026: the owner's approved lines, 32,091 words in 15 manuscripts (engine/scripts/doubt_refit.py), lexicon = Sefaria + open sources + the manuscript's approved words (leave-one-page-out). Thresholds keep the catch of real errors of the weights before (13,893 marked, 7,793 high). On manuscripts left out of the fit: correct words marked 1,895 -> 1,280, marked high 90 -> 96. Before: toledano-rh + 72fe, 30.11.2026."
}
