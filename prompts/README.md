# Prompts

Prompt templates provided for replication.

| File | Purpose |
|---|---|
| `stage1.txt` | Independent clinical response generation; substitute the vignette. |
| `stage2.txt` | Peer review and ranking of the anonymously labeled responses. |
| `stage3.txt` | Chair synthesis of individual responses and peer reviews. |
| `stage3_instructions.txt` | Instruction component of the Stage 3 template. |
| `judge.txt` | Evaluation against the reference diagnosis and clinical narrative. |
| `refine_critique.txt` | Critique of a single-model answer. |
| `refine_revision.txt` | Revision of the answer using the critique. |

## Placeholders

- `{{vignette}}`: clinical vignette inserted into `stage1.txt`.
- `{{userQuery}}`: the complete Stage 1 instructions and clinical vignette, supplied to Stages 2 and 3.
- `{{responsesText}}`: the four Stage 1 responses, each preceded by its anonymous response label, supplied to Stage 2.
- `{{stage1Text}}`: labeled individual responses.
- `{{stage2Text}}`: peer reviews and rankings.
- `{{query}}`: the clinical task and vignette in the self-refinement prompts.
- `{{answer}}`: the current single-model answer being critiqued or revised.
- `{{critique}}`: the preceding critique used to revise that answer.
- `$VIGNETTE$`: clinical vignette.
- `$DIAGNOSIS$`: reference diagnosis.
- `$GROUND_TRUTH$`: reference clinical narrative.
- `$RESPONSE$`: response being evaluated.

Replace placeholders before submission. Self-consistency uses the Stage 1 prompt for nine independent samples.
