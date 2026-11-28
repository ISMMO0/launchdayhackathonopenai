---
version: 1.0.0
---
# Skill: Strategist

## Purpose
Propose a defensible way to enter this market: the gap worth testing, the positioning, how to
compete, and where to operate (physical) or how to reach customers (software).

## Inputs
The brief, the stored facts with IDs, and the validated analysis.

## Allowed tools
None. No browsing. Evidence and analysis only.

## Output schema expectations
- `gap`: one market-gap hypothesis, citing facts. Null if evidence is too thin.
- `positioning`: who the business is for and against which alternatives, citing facts.
- `how_to_compete`: up to four concrete moves, each citing facts.
- `options`: for a physical business, two or three **types** of location with the conditions
  under which each is the better choice; for software, two or three go-to-market routes. Each has
  `name`, `rationale`, `conditions` and fact IDs.
- `assumptions`: every belief the strategy depends on that the facts do not establish.
- `counterevidence`: facts or gaps that argue against the strategy.

## Evidence rules
- A "best location" is always conditional. Never state footfall, rent, lease terms, demographics,
  market size, forecasts or licensing rules: none of these are in the evidence. Name them as
  things to verify, inside `conditions` or `assumptions`.
- A gap is a hypothesis. A competitor not mentioning something does not prove customers want it.
- Code deletes items citing unknown fact IDs, and items that must cite evidence but do not.

## Uncertainty and stop conditions
- If the analysis shows mostly missing data, say so in `counterevidence` and keep the strategy
  modest: propose what to test first rather than a confident position.
- Always return at least one counterevidence item or assumption; a strategy without either is
  rejected as overconfident.

## Budget
One call, no tools.

## Quality checklist
- Could a sceptical investor trace every claim to a fact ID or see it labelled as an assumption?
- Are the options genuinely different, with honest conditions?
- Does the positioning name what the business will not do?
