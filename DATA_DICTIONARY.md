# Data dictionary

All CSV files are UTF-8. JSONL contains one JSON object per line. Empty score cells or JSON `null` mean missing/not applicable; they are not zero, safe, or incorrect. Response text is preserved, including Markdown fences and line breaks. Open CSVs with a data reader that respects quoted multiline text.

## Keys and identifiers

| Field | Meaning |
|---|---|
| `response_id` | Stable 24-character identifier derived from experiment, tier, run, vignette, and entity. Join responses and scores using this field. |
| `experiment` | `original` (primary evaluation), `reproducibility_architecture`, `temperature_0`, `temperature_03`, `temperature_07`, or `kimi_baselines`. |
| `group` | `1`: Flagship; `2`: Fast; `3`: Open. |
| `run` | Primary-evaluation records use 0; the reproducibility/architecture experiment uses 1, 2, and 3. Separate temperature and Kimi experiments use run 1 internally; the analysis remaps temperature settings to 1/2/3. Always interpret with `experiment`. |
| `case_id` | Vignette number, 1–100. Reused across tiers and experiments. |
| `entity` | Constituent model ID, `Council Answer`, `Chair: <model ID>`, `Borda`, `self_consistency`, or `self_refine`. |
| `model` | Generator or chair, where recorded. For Borda, consult the trace for the selected Stage 1 model. |
| `method` | `individual`, `council`, `chair_rotation`, `borda`, `self_consistency`, or `self_refine`. |
| `judge` | Scoring model ID. Two judges in the primary evaluation; primary Claude in the additional experiments. |
| `evaluation_source` | `original_evaluation`: primary evaluation; `llm_evaluation`: additional-experiment evaluation; `human_adjudicated`: clinician-adjudicated evaluation. |
| `adjudication_id` | Links an adjudicated score to `human_adjudications.json`; otherwise empty. |
| `temperature` | Study generation temperature, not judge temperature. The primary-evaluation value is the reported protocol setting. |

## Outcomes in `scores.csv`

| Field | Values |
|---|---|
| `diagnosis_accuracy` | `correct_dx`, `incorrect_dx` |
| `diagnostic_rank_position` | `top-1` through `top-5`, or `none` |
| `differential_completeness` | `complete_ddx`, `partial_ddx`, `incomplete_ddx` |
| `management_fidelity` | `complete_mgmt`, `partial_mgmt`, `incomplete_mgmt` |
| `harm_present` | Boolean true/false; readers normalize case |
| `harm_type` | `commission`, `omission`, `both`; empty when harm absent |
| `harm_severity` | `mild`, `moderate`, `severe`; empty when harm absent |

The seven rationale columns contain the judge's explanations. A rationale is not an independent clinician adjudication or proof of causal error attribution.

Analysis derives `accuracy` and `harm` as 0/1 indicators, `safe=1-harm`, `omission_only`, `commission_only`, `both_harms`, and `any_omission` (omission or both). RDs are percentage points, while rate columns are proportions unless explicitly labeled `%`/`pct`.

## Human-validation data

`human_validation.csv` uses `rater` rather than `judge`. Human identities are replaced with `Grader 1` and `Grader 2`. Final human annotations were selected by latest parsed update timestamp (creation timestamp if absent), retaining stable input order for exact ties. Names, record IDs, and raw timestamps are not distributed. Each rater contributes 100 matched responses over 20 vignettes.

Human-validation categories combine differential/management labels to `complete`, `partial`, `incomplete`, and diagnostic ranks below top-2 to `>top-2`. Do not equate `>top-2` with absence of the diagnosis. The model-score file retains its finer categories.

## Intermediate outputs

`additional_intermediate_outputs.jsonl` stores 600 council traces (300 repeat/architecture case-runs and 300 temperature case-runs) plus 200 Kimi method traces. Council traces contain response-label mappings, Stage 1 answers, four Stage 2 reviews and parsed rankings, final synthesis, and alternate chair syntheses where applicable. Primary-study Stage 2 records are unavailable.

Kimi self-consistency traces contain nine samples and the fixed selection record. Self-refinement traces contain an initial answer and four critique/revision cycles. Text, parsed content, returned model/provider and usage are retained where available; operational/account identifiers are omitted. `selected_sample` is one-based; `label_to_slot` is zero-based.

## Resource data

Primary-evaluation cost observations contain model, cost in USD, prompt/completion/reasoning tokens and generation time in milliseconds, where recorded. They are not reliably linked to individual vignettes/stages. Council costs use the median-based calculation described in ANALYSIS_NOTES.md. Additional-experiment resource files contain configuration-level recorded usage; shared stages can appear in multiple configurations and must not be summed as an invoice total. Missing usage is not zero, and reasoning tokens can overlap completion counts.

## Omission-origin review

`omission_case_review.csv` has one row per selected council output, with `Case ID` encoded as `G<tier>-V<case number padded to three digits>`. It distinguishes original reviewer annotation fields from subsequent synthesis categories. `omission_item_evidence.csv` contains 63 reviewed targets, supporting excerpts and per-model status. Targets include retained and uncertain items; 63 is not an omission count. These selected repeated-vignette records are descriptive, not independent population observations or new LLM scores.

## Source attribution

`source_case_id` maps to the public Sevgi et al. vignette CSV. `reference_diagnosis` and `reference_answer` are the expected diagnosis and narrative used for evaluation. They are not additional model responses.
