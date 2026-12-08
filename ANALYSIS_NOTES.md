# Analysis conventions and verification

## Main comparisons

Accuracy and harm risk differences use binomial identity-link GEE, vignette clustering, robust sandwich standard errors and an exchangeable working correlation. RD is council minus comparator in percentage points: positive accuracy and negative harm RDs favor the council. Each original pairwise comparison has 100 matched vignettes; a pooled comparison includes 100 council and 400 individual responses, clustered into 100 vignettes. These are not 500 independent cases.

Differential and management completeness use cumulative-logit ordinal GEE without a redundant intercept; POR > 1 favors greater completeness. Convergence and undefined estimates are retained. An identical paired binary outcome has RD 0 but no estimable GEE Wald interval; it is not presented as proof of equivalence.

Conditional harm-type comparisons use binary GEE with an independence working correlation. Harm severity uses cumulative-logit ordinal GEE with an exchangeable working correlation.

## Agreement

Human binary agreement uses unweighted Cohen's kappa and 50,000 percentile bootstrap draws of the 20 whole vignettes, seed 42 (`default_rng`, numeric case order), retaining all five responses and both ratings within each selected vignette. Undefined kappa replicates are excluded. Human-validation analyses use the finalized ratings: Grader 2 has 89% accuracy and 47% harm presence.

Inter-LLM agreement uses unweighted Cohen's kappa with a 2,000-draw whole-vignette bootstrap (Supplemental Table 8).

Repeatability and cross-temperature/chair agreement use unweighted Fleiss' kappa, raw mean pairwise agreement, unanimous agreement, and 2,000 whole-vignette bootstrap draws (seed 42), restricted to accuracy and harm presence as reported in Supplemental Tables 18, 21 and 23. These compare judged outcome categories, not exact diagnosis wording.

The efficacy agreement analysis among human–Claude harm-discordant responses is descriptive. Conditioning on disagreement does not identify which diagnostic or management difference caused the harm judgment, and it does not replace clinical error review.

## Borda and Kimi selection

Each reviewer assigns ranks 0–3 to the four Stage 1 responses. Rank sums are minimized; this is equivalent to maximizing conventional Borda points 3–0. A tie follows the fixed anonymous-label order. The full selected Stage 1 response is evaluated unchanged. The analysis independently rederives every selection from saved Stage 2 rankings.

Self-consistency uses plurality over nine normalized primary diagnoses. Fixed aliases and Unicode/punctuation normalization are applied; ties and selection of a complete answer follow the earliest sample index. The judge never selects a sample. Self-refinement evaluates the fourth revision after four fixed critique/revision cycles. Nine calls per method are not a token-matched compute budget.

## Costs and top-n

Primary-evaluation individual-model cost is median cost per successful API call. Council cost is twice the sum of the four member medians plus the chair median. Judge costs are excluded. Primary-evaluation cost observations are not linked to individual cases or stages.

Top-1 uses binary diagnosis accuracy; higher ranks use the recorded rank scores. Missing or inapplicable harm type/severity values are excluded from confusion matrices and conditional agreement, not treated as an extra clinical category.

## Reference checks

`reference_tables/` contains frozen analysis outputs. `analysis/reproduce.py` computes estimates from `data/`, then joins corresponding rows and checks numerical agreement with tolerance (1e-7 absolute, 1e-5 relative). Failed checks stop the run, including under `python -O`. The verification file records a running or failed status unless every required verification group completes successfully. Undefined/non-converged fits are excluded from numerical target checks and remain flagged in the results.

The main-study and additional-experiment effect estimates, agreement calculations, human-validation intervals, costs, Borda selections and final Kimi answer links have explicit checks. Numbered tables map the calculations to the manuscript supplement.

Confidence intervals and P values are two-sided and unadjusted for multiplicity. Additional-experiment comparisons are exploratory. Nonsignificance does not establish equivalence or absence of bias.

The Pareto frontier excludes configurations for which another has no greater cost and no lower performance, with at least one strict improvement. More expensive equal-accuracy configurations remain plotted but are not frontier members.
