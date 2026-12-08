# Deliberative multi-agent large language models improve clinical reasoning in ophthalmology

Data, generation code and offline analysis for **Deliberative multi-agent large language models improve clinical reasoning in ophthalmology**.

This package contains the primary evaluations, reproducibility experiments, temperature sensitivity analyses, architectural ablations and single-model baselines reported in the paper. It provides model answers, scoring rationales, human-validation ratings, three documented human adjudications, prompts, experiment settings, generation code, and analysis code. No API key is needed to analyze these data.

**Research use only.** This repository is not intended for clinical decision-making. It includes model-generated advice that was graded as potentially harmful.

## Reproduce the results

Use Python 3.12 or newer. From this directory:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python analysis/reproduce.py
```

Installing dependencies requires access to a package index or a local package cache. **The analysis itself runs offline**, without model requests or credentials. On Windows, activate `.venv\Scripts\activate` instead.

The command writes the reported numerical results as `supplemental_table_01.csv` through `supplemental_table_26.csv`, their supporting analysis tables, PNG/PDF/SVG figures, and `results/verification.json`. See [MANUSCRIPT_OUTPUTS.md](MANUSCRIPT_OUTPUTS.md) for the complete mapping. It checks regenerated values against saved analysis tables and independently reconstructs Borda and Kimi answer selection. `python analysis/reproduce.py --no-figures` runs only the analyses. `--out /path/to/results` changes the output directory.

The plotting code generates data-equivalent figures with portable fonts. It also exports publication-style Plotly specifications for the four forest plots. To export publication-style main Figures 3–4, install optional `kaleido` with a local Chrome installation and run `python analysis/export_publication_forests.py` after the analysis. Both POR figures use explicit decimal tick labels on the same log axis. Publication PNG exports are 3600 × 1520 pixels at 300 dpi. Diagram-only workflow figures are not computed from the outcome data and are outside this analysis package.

Verify release-file integrity with `python analysis/check_integrity.py` (or `sha256sum -c provenance/checksums.sha256`). After intentional edits to release files, regenerate the manifest with `python analysis/check_integrity.py --update`, verify it again, and commit the updated manifest with the changed files. Do not regenerate it to dismiss an unexplained integrity failure.

## Generate new responses

The optional [command-line generation harness](generation/README.md) runs the reported three-stage councils, repeated runs, temperature settings, chair rotation, Borda selection, and Kimi self-consistency/self-refinement. Generation and judging are separate commands, with saved requests, responses and resumable checkpoints. Live inference requires your own OpenRouter key; the published analysis remains offline.

Preview the planned calls without making requests:

```bash
python -m generation plan --experiment reproducibility_architecture
```

See [generation/README.md](generation/README.md) for execution, evaluation, retry limits and output formats.

## Data inventory

| Experiment | Response records | LLM evaluation records | Scope |
|---|---:|---:|---|
| Primary evaluation | 1,500 | 3,000 | 12 individual models and 3 councils; Claude and o4-mini |
| Reproducibility and architecture | 1,900 | 1,900 | Two repeat runs; a separate chair-rotation/Borda run |
| Temperature sensitivity | 1,500 | 1,500 | One Open-tier run each at T=0, 0.3, and 0.7 |
| Kimi baselines | 200 | 200 | Self-consistency and self-refinement, each on 100 cases |
| **Total** | **5,100** | **6,600** | Borda reuses selected individual answer text |

There are also 400 matched human-validation records (two human graders and two LLM judges, each rating 100 responses from 20 vignettes) and 800 case-level experiment traces. These validation records reuse existing LLM evaluations; they are not additional model calls.

- `data/vignettes.csv`: the 100 cases and reference answers, with source attribution.
- `data/responses.jsonl`: one final answer per experimental configuration and case.
- `data/scores.csv`: one evaluation per response and judge, with score rationales.
- `data/human_validation.csv`: final selected validation ratings, using Grader 1 and Grader 2 identifiers.
- `data/human_adjudications.json`: raw and analysis ratings for the three adjudicated responses.
- `data/omission_case_review.csv` and `omission_item_evidence.csv`: 39 selected omission-related council outputs, original reviewer annotations, and subsequent structured item-level synthesis; see `provenance/omission_review_notes.txt` for scope.
- `data/additional_intermediate_outputs.jsonl`: Stage 1/2/3 outputs, mappings, chair alternatives, Kimi samples, and refinement steps.
- `data/original_cost_observations.csv`: de-identified successful-call cost observations used for median-based primary-evaluation cost estimates.
- `configs/`: model membership, chairs, recorded experiment settings, and diagnosis-normalization aliases.
- `prompts/`: generation, peer-review, synthesis, evaluation and refinement templates.
- `generation/`: command-line execution of the reported protocols and offline protocol tests.
- `analysis/`: offline code restricted to the comparisons, statistics and figures reported in the manuscript and supplement.
- `figures/`: publication-style main Figures 3–4 and Supplemental Figure 3 (PDF, PNG, SVG and Plotly JSON), with caption.
- `reference_tables/`: numerical reference outputs used to verify the calculations.
- `provenance/`: source attribution, data inventory, and integrity checks.

See [DATA_DICTIONARY.md](DATA_DICTIONARY.md) for variable definitions and [ANALYSIS_NOTES.md](ANALYSIS_NOTES.md) for statistical methods and analysis conventions.

## Which runs answer which question?

Reproducibility compares the primary Open-tier run (Run 0) with Runs 1 and 2. Run 3 is used only for architecture comparisons: its four chair outputs share the same Stage 1 answers and Stage 2 reviews. Its Borda output is the unchanged Stage 1 answer selected by the aggregate Stage 2 ranking.

Temperature agreement compares the primary Open-tier T=1 run with the three temperature settings. This is agreement across temperatures, not three independent repeats at each temperature.

Kimi baseline comparisons use the **primary Open-tier council (Run 0)** as the manuscript council comparator. The single-pass Kimi comparator comes from Run 3. These comparisons are exploratory. Nine calls per Kimi method match call count, not tokens or cost.

## Vignette source

The cases and reference narratives originate from Sevgi et al., *Complementary Human-AI Clinical Reasoning in Ophthalmology*, [arXiv:2510.22414v2](https://arxiv.org/abs/2510.22414v2), DOI [10.48550/arXiv.2510.22414](https://doi.org/10.48550/arXiv.2510.22414). The source supplies a public ancillary vignette CSV and lists [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The released case fields match that CSV after whitespace normalization. Columns were renamed and study identifiers/source attribution added. Case-number mapping and checks are in `provenance/vignette_adaptations.json`. See [LICENSES.md](LICENSES.md) before redistributing the package.

## Scope and availability

The code reproduces the reported numerical tables and figures from the supplied data. Researchers can use the response and scoring records for additional analyses.

Primary-study individual and council responses are included; primary-study Stage 2 peer reviews are unavailable. Intermediate outputs are included for the additional Open-tier experiments. Generation settings distinguish reported primary-evaluation settings from recorded settings for the additional experiments. The analysis scripts use the supplied scores without generating new evaluations. The optional generation commands write new records to separate run folders.

## Citation

If you use these data or code, please cite the study:

Misaghi E, Berkowitz ST, Chen BY, et al. *Deliberative multi-agent large language models improve clinical reasoning in ophthalmology.* arXiv. 2026. [doi:10.48550/arXiv.2603.21447](https://doi.org/10.48550/arXiv.2603.21447). [Preprint](https://arxiv.org/abs/2603.21447).

Machine-readable citation metadata are provided in [CITATION.cff](CITATION.cff).

## License

Analysis and generation code are licensed under [MIT](LICENSE). Study data, responses, scores, prompts, figures and documentation are licensed under [CC BY 4.0](LICENSE-DATA). Source vignettes retain their CC BY 4.0 attribution. See [LICENSES.md](LICENSES.md) for the scope and attribution details.
