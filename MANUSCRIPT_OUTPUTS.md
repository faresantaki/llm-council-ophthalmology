# Reported results reproduced by this repository

The code reproduces the numerical results reported in the manuscript and supplemental materials. Raw response and scoring data are available for independent research.

Run `python analysis/reproduce.py`. Numerical tables appear under `results/`; figures appear under `results/figures/`. CSVs contain full-precision numerical results rather than typeset manuscript layouts. Rates are proportions unless a column explicitly says `percent`; RDs are percentage points; odds ratios and kappa are dimensionless. Table 15's incremental cost and benefit columns are per vignette: multiply `delta_cost`, `delta_accuracy` and `harms_avoided` by 100 for the manuscript's per-100-vignette display. Cost-effectiveness ratios require no scaling.

| Supplemental table | Generated CSV | Reported content |
|---|---|---|
| 1 | `supplemental_table_01.csv` | Primary-evaluation accuracy and harm rates |
| 2 | `supplemental_table_02.csv` | Diagnostic overlap and coverage |
| 3 | `supplemental_table_03.csv` | Safety overlap and coverage |
| 4 | `supplemental_table_04.csv` | Harm-type distribution and RDs |
| 5 | `supplemental_table_05.csv` | Harm-severity distribution and POR |
| 6 | `supplemental_table_06.csv` | Omission-review categories |
| 7 | `supplemental_table_07.csv` | Complete differential and management rates |
| 8 | `supplemental_table_08.csv` | Agreement between the two LLM judges |
| 9 | `supplemental_table_09.csv` | Sensitivity-judge accuracy RDs |
| 10 | `supplemental_table_10.csv` | Sensitivity-judge harm RDs |
| 11 | `supplemental_table_11.csv` | Human-validation marginal rates |
| 12 | `supplemental_table_12.csv` | Human/LLM diagnosis agreement |
| 13 | `supplemental_table_13.csv` | Human/LLM harm agreement |
| 14 | `supplemental_table_14.csv` | Raw efficacy agreement in harm-discordant cases |
| 15 | `supplemental_table_15.csv` | Incremental cost-effectiveness |
| 16 | `supplemental_table_16.csv` | Repeated-run accuracy RDs |
| 17 | `supplemental_table_17.csv` | Repeated-run harm RDs |
| 18 | `supplemental_table_18.csv` | Repeated-run accuracy/harm Fleiss agreement |
| 19 | `supplemental_table_19.csv` | Temperature-specific accuracy RDs |
| 20 | `supplemental_table_20.csv` | Temperature-specific harm RDs |
| 21 | `supplemental_table_21.csv` | Cross-temperature accuracy/harm Fleiss agreement |
| 22 | `supplemental_table_22.csv` | Four chairs versus pooled individuals |
| 23 | `supplemental_table_23.csv` | Agreement across four chairs |
| 24 | `supplemental_table_24.csv` | Borda versus pooled individuals; each chair versus Borda |
| 25 | `supplemental_table_25.csv` | Kimi baseline rates and manuscript comparators |
| 26 | `supplemental_table_26.csv` | Kimi baselines versus primary council (Run 0) and single-pass Kimi (Run 3) |

Tables 27–29 are prompt descriptions, supplied as text under `prompts/`; they are not numerical analyses. The worked clinical examples derive from the released vignette, response and scoring records.

| Figure | Generated stem under `results/figures/` |
|---|---|
| Main Figure 1 | `accuracy_forest` |
| Main Figure 2 | `harm_forest` |
| Main Figure 3 | `differential_completeness_forest` |
| Main Figure 4 | `management_fidelity_forest` |
| Supplemental Figure 1 | `supp_1_topn` |
| Supplemental Figure 2 | `supp_2_judge_confusion_matrices` |
| Supplemental Figure 3 | `supp_3_accuracy_cost` |
| Supplemental Figure 4 | `supp_4_no_harm_cost` |

Each numerical figure is exported as PDF, PNG and SVG. The four forest plots also have publication-style Plotly JSON. Publication-style main Figures 3–4 and Supplemental Figure 3 exports are provided in the repository's `figures/` directory. Main Figures 5–6 are workflow diagrams, not statistical outputs; no generation code for those diagrams is claimed here.

Supporting CSVs contain the component estimates used by these tables and figures. Selection audits, validation flags and verification manifests provide reproducibility checks.
