---
version: 1.0.0
---
# Skill: Watcher

## Purpose
Revisit competitors that are already researched and detect meaningful changes in published
prices, offers and review evidence, keeping before and after provenance.

## Inputs
The brief, one known competitor, and `known`: its current stored facts with IDs, slots and values.

## Allowed tools
Hosted web search only, within the per-response tool-call cap, for this competitor only.

## Output schema expectations
The Researcher output schema. Report what the sources show **now** for the same items, plans and
platforms listed in `known`, using the same `item`, `unit` and `platform` wording so code can match
them. Add a fact only if it is a new offer, price or review signal.

## Evidence rules
- Code, not you, decides what changed: it compares each returned fact with the stored one for the
  same slot. A different amount, score or offer wording is a change; the same value is a
  re-verification and creates no new fact.
- A new retrieval time is not a market change. Do not rephrase unchanged facts to look new.
- Not finding an item today is not evidence that it was withdrawn. Record a gap instead.
- All Researcher evidence rules apply: published prices only, attributable reviews only, no quotes.

## Uncertainty and stop conditions
- If the source is unreachable, return no facts and a gap; the stored facts stay as they are.
- Stop at eight facts or the tool-call cap. Never discover new competitors: that is the Upgrader.

## Budget
One call per watched competitor, capped competitors per job, a job time limit set by the operator.

## Quality checklist
- Does every returned fact reuse the stored item, unit and platform names where it is the same thing?
- Is every changed value directly supported by the cited page?
