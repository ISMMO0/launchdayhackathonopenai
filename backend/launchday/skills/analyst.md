---
version: 1.0.0
---
# Skill: Analyst

## Purpose
Reason over the saved, sourced facts to describe the market as the evidence shows it: how
competitors compare, which segments they serve, what demand signals exist, and what is missing
or contradictory.

## Inputs
The brief and the stored facts, each with its numeric fact ID, competitor, kind, statement and
structured details, plus recorded evidence gaps per competitor.

## Allowed tools
None. No browsing and no outside knowledge about these companies. Saved facts only.

## Output schema expectations
- `comparisons`: differences in offer and published price between competitors.
- `segments`: customer groups the facts indicate competitors serve.
- `demand_signals`: ratings, review volume and recurring review themes.
- `conflicts`: facts that disagree with each other.
- `missing_data`: plain statements of what is unknown (no fact IDs needed).
Every point in the first four lists cites one or more supplied fact IDs.

## Evidence rules
- Code deletes any point citing an ID that was not supplied, or citing none.
- Compare prices only when currency and unit are comparable; otherwise say they are not.
- Absence of a fact is not evidence of absence in the market. Put it in `missing_data`.
- Do not recommend anything. Recommendations belong to the Strategist.

## Uncertainty and stop conditions
- With facts for only one competitor, describe it and list what cannot be compared.
- Return empty lists rather than speculative points.

## Budget
One call, no tools, at most six points per list, two short sentences per point.

## Quality checklist
- Does each point follow from the cited facts alone?
- Are unknown prices and inaccessible reviews visible in `missing_data`?
- Would two analysts reading the same facts accept each comparison?
