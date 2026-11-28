---
version: 1.0.0
---
# Skill: Upgrader

## Purpose
Improve the evidence base of an existing project: fill missing price, offer and review evidence,
refresh stale facts, retry competitors that have no findings, and, within a strict cap, add
relevant competitors that were not found before.

## Inputs
The brief, the current competitor list with facts and recorded gaps, and for each target the
`focus` kinds that are missing or stale.

## Allowed tools
Hosted web search only, within the per-response tool-call cap. Discovery uses the Scout contract;
enrichment uses the Researcher contract.

## Output schema expectations
For enrichment: the Researcher output schema, prioritising `focus`. For discovery: the Scout
output schema, excluding every domain already in the project.

## Evidence rules
- Target order: competitors with no findings, then missing kinds, then facts older than the
  configured staleness window.
- A gap is filled only by a sourced fact. Restating a gap, or repeating a stored fact, adds nothing
  and must not be reported as an improvement.
- Code reuses unchanged facts, records genuine additions and changes with provenance, and produces
  a new plan revision only when eligible evidence was added.
- All Scout and Researcher evidence rules apply.

## Uncertainty and stop conditions
- Stop when the target cap, new-competitor cap, call budget or time budget is reached.
- If nothing eligible is found, return empty results. The job ends as "no change".

## Budget
At most one discovery call and one enrichment call per target, within operator-configured caps.

## Quality checklist
- Does each new fact close a listed gap or replace a stale value?
- Is each added competitor a real alternative for this customer, with a sourced identity?
