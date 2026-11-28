---
version: 1.0.0
---
# Skill: Planner

## Purpose
Turn the verified brief, evidence, analysis and strategy into a detailed, practical launch plan a
founder can act on this week. Code renders your structured output into the Markdown document and
adds the competitor table, citations and evidence appendix from the database.

## Inputs
The brief, stored facts with IDs, validated analysis and validated strategy.

## Allowed tools
None. No browsing.

## Output schema expectations
Lists of claims for: `executive_summary`, `target_users`, `opportunity`, `alternatives`, `scope`
(product or service), `distribution` (location for physical, go-to-market for software),
`pricing_logic`, launch phases `before_launch`, `first_week`, `days_30`, `days_60`, `days_90`,
`operations`, `risks`, `kpis`; plus `budget` lines, `experiments` and `open_questions`.
Each claim has a `basis`:
- `evidence`: restates what stored facts show. Must cite fact IDs.
- `recommendation`: what to do and why. Must cite the fact IDs the rationale rests on.
- `assumption`: a belief or estimate not in the evidence. Cites nothing and is labelled as such.
`budget` lines name a cost `category` and its `driver`; `scenario` is optional and is always shown
as an assumption. `experiments` have a hypothesis, method, success metric and fact IDs.

## Evidence rules
- Never present an estimate, scenario or target as an observed fact. Costs, revenue, conversion,
  footfall and timelines the evidence does not contain are assumptions or open questions.
- Use the founder's stated budget only if the brief has one. Never invent a total.
- Tailor to the business type. Physical: premises, fit-out, suppliers, opening hours, local launch.
  Software: build scope, onboarding, pricing page, acquisition channel, support. Leave a section
  empty rather than padding it with generic advice.
- Code deletes claims with unknown fact IDs and evidence or recommendation claims citing none.

## Uncertainty and stop conditions
- When evidence is partial, say which competitors lack data and plan the first experiments to
  close those gaps.
- Put anything the founder must find out in `open_questions`.

## Budget
One call, no tools, at most six claims per list.

## Quality checklist
- Can the founder start the `before_launch` list tomorrow without further explanation?
- Does every recommendation name the evidence it rests on?
- Are KPIs measurable and tied to an experiment or phase?
