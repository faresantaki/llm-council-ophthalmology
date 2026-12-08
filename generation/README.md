# Generating and evaluating responses

This command-line implementation runs the study protocols using the supplied prompts and settings. Generation and evaluation are separate commands. It requires Python 3.12 or newer and uses the standard library; analysis dependencies are needed only for the offline analysis scripts.

## Protocols

Counts below are for all 100 vignettes, before retries.

| `--experiment` | Generation | Final answers | Evaluation records |
|---|---:|---:|---:|
| `primary` | 2,700 calls | 1,500 | 3,000, with Claude and o4-mini |
| `reproducibility_architecture` | 3,000 calls | 1,900 | 1,900, with Claude |
| `temperature_0` | 900 calls | 500 | 500, with Claude |
| `temperature_03` | 900 calls | 500 | 500, with Claude |
| `temperature_07` | 900 calls | 500 | 500, with Claude |
| `kimi_baselines` | 1,800 calls | 200 | 200, with Claude |

- **Primary:** all three four-model tiers, at temperature 1.0. The primary evaluation is Run 0.
- **Reproducibility and architecture:** Open-tier Runs 1 and 2 repeat the default council at temperature 1.0. Run 3 generates a separate set of Stage 1 answers and Stage 2 reviews, then synthesizes them with each of the four chairs. Borda also uses Run 3. Runs 1 and 2 are the repeats compared with the supplied primary Run 0.
- **Temperature:** one Open-tier run per specified temperature; the temperature applies to all three generation stages. Evaluation settings remain fixed.
- **Kimi baselines:** nine independent samples for self-consistency, plus a separate initial answer and four critique–revision cycles for self-refinement. Each method uses nine generation calls per case. These are single-model experiments; they contain no council. The full cohort contains 100 cases, ordered with a stratified first 50 using seed 42. Call counts are matched, not tokens or monetary cost.

Settings are read from [the configuration files](../configs/). Primary generation uses the reported protocol; additional experiments use the recorded settings. Primary request payloads are not included in the study archive. Model versions and provider behavior can change, and some listed models may no longer be available. The runner does not substitute another model. Re-execution can produce different responses; use the supplied data to reproduce the manuscript's numerical results.

## Commands

Run commands from the repository root. Inspect a plan without making requests:

```bash
python -m generation plan --experiment reproducibility_architecture
```

For live inference, set `OPENROUTER_API_KEY` in your shell environment. The key is read at request time and is not written to the run folder or configuration. The `generate` and `judge` commands make billable OpenRouter requests.

```bash
python -m generation generate \
  --experiment reproducibility_architecture \
  --out generated_runs/open \
  --max-calls 4000

python -m generation judge \
  --out generated_runs/open \
  --max-calls 6500
```

`--max-calls` is a **cumulative attempt limit for the folder**, including generation, judging, failed requests, and retries. It is not a token or dollar limit. The second command therefore needs a limit that includes the preceding generation calls. The example limits allow room for retries; they do not request that many calls when fewer suffice.

Use the other experiment names from the table with separate output folders. For a small execution check, add `--case-ids 1 2` to `plan` or `generate` and use a separate folder. Omit this option for the reported 100-case cohort. A subset folder cannot be expanded into a different cohort; keep its records and create a separate full-cohort run.

Repeat the identical command to resume. Accepted responses are reused only when their request fingerprints match. Increase `--max-calls` if the cumulative budget has been reached. A folder lock prevents two processes from modifying the same run. The manifest fixes the code, cases, prompts and settings; changed inputs require a new folder. Judging is blocked until every expected final answer has been generated and validated.

## Prompt assembly and selection

Stage 1 receives the vignette through `stage1.txt`. Its answer contains `diagnosis`, `differential` and `management`. Stage 2 receives the full Stage 1 question and all four answers under shuffled labels `Response A`–`Response D`; the mapping is saved. Stage 3 receives that question, the labeled answers and the full four peer reviews as `Reviewer 1`–`Reviewer 4`. `stage3_instructions.txt` is appended to `stage3.txt`. All chairs in Run 3 receive the same synthesis input.

Borda sums zero-based ranks, from 0 for best to 3 for worst, across the four complete rankings. The lowest sum wins; ties use the earliest anonymous label. The selected Stage 1 answer is retained unchanged. No synthesis call is made for Borda.

Self-consistency groups diagnoses using Unicode normalization, case folding, punctuation removal, whitespace normalization and the supplied alias dictionary. The plurality group wins; the earliest sampled answer breaks ties and supplies the unchanged full response. Self-refinement uses `refine_critique.txt` and `refine_revision.txt` for four fixed cycles and retains the last revision. Neither selection uses judge scores.

Evaluation uses the single [judge template](../prompts/judge.txt), filled with the vignette, reference diagnosis, reference narrative and answer. Its wrapper says `Model Response (Anonymous response)` and supplies no model or arm label. Reference fields are provided only to evaluation, not to response generation. Claude uses temperature 0 and a 2,048-token completion limit. The primary o4-mini evaluation omits temperature and uses a 16,384-token limit. For additional experiments, identical complete judging requests can share one evaluation, with an explicit link for every output; Borda therefore requires no duplicate call for its selected individual answer. There are at most 1,800 distinct judging calls for the 1,900 reproducibility/architecture evaluation records, before retries.

Generation uses the configured temperature and top-p, without an added reasoning override or completion-token cap. Additional-experiment generation uses throughput-prioritized routing (`:nitro` and the configured provider preferences); judging retains its own routing. Provider fallback is within the requested model, not substitution of a different model.

## Saved outputs and retries

Each folder contains:

- `manifest.json`: frozen cases, prompts, settings, code hashes and planned counts.
- `calls/`: complete request payloads and provider responses, including returned usage and generation IDs, with separate failed-attempt records.
- `attempts.jsonl`: persistent attempt ledger for call limits and retries.
- `traces/`: Stage 1 answers, Stage 2 text and parsed rankings, label mappings, chair outputs, Borda selection, or Kimi samples and refinement steps.
- `outputs.json` and `exports/responses.csv`: final answers and links to the calls that produced them.
- `judgments.json` and `exports/scores.csv`: judge outcomes, rationales and reuse links.
- `exports/stage_responses.csv`: a readable index of all recorded stages, including prompts, response text, parameters and usage.
- `generation_status.json`, `judge_status.json` and, when applicable, `unresolved_judgments.json`: completion or failure status.

Requests use a 240-second timeout and up to three retries for temporary failures or invalid response structure. Stage 1 and Stage 2 use up to four concurrent calls. The request is unchanged on retry, and each returned attempt is retained. Retry limits persist across restarts. Inconsistent diagnosis/rank fields are flagged rather than converted to a different clinical score; exhausted evaluations remain unresolved. The runner does not apply human adjudications automatically.

Generated folders are excluded by `.gitignore`. These commands write new run records and do not replace the published responses, scores, cost estimates, tables or figures. The offline analysis scripts continue to use the supplied study data.

## Offline checks

```bash
python -m unittest generation.test_protocol -v
```

Tests block network connections, simulate provider responses, exercise interrupted runs and retries, check the expected call counts and settings, and reproduce all 100 Borda selections and all 200 Kimi final-answer selections from the supplied traces. No model requests are made by these tests.
