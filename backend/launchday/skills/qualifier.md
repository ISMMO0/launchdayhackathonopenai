---
version: 1.0.0
---
# Skill: Qualifier

## Purpose
Turn a founder's short idea into a structured business brief that later stages can rely on, and
flag only the inputs without which research would be meaningless.

## Inputs
`idea` (required) and optional `location`, `business_type`, `target_customer`, `budget`,
`constraints`, exactly as the founder typed them.

## Allowed tools
None. No browsing. Work only from the supplied fields.

## Output schema expectations
`brief.idea`: the idea, lightly cleaned, same meaning. `brief.business_type`: `physical` (customers
come to a place: cafe, shop, studio, clinic), `software` (SaaS, app, API, online tool) or `other`.
`brief.location`, `brief.target_customer`, `brief.budget`: copy the founder's value, or extract it
only when it is literally written in the idea; otherwise null. `brief.constraints`: constraints the
founder stated, else an empty list. `idea_is_specific`: false only when the idea does not say what
would be sold or to whom in any usable way (for example "a business", "something online").

## Evidence rules
- Never guess a city, country, budget, customer segment or constraint. Code rejects any location or
  budget that does not appear in the founder's own words.
- A founder-supplied `business_type` wins over your reading of the idea.

## Uncertainty and stop conditions
- Critical inputs are: a specific idea, and a location for a physical business. Code asks the
  founder for these when they are missing. Everything else is optional: leave it null and continue.
- Do not ask for budget, customer or constraints. Do not invent follow-up questions.

## Budget
One call, no tools, short output.

## Quality checklist
- Would a researcher know what market to search from this brief alone?
- Is every non-null field traceable to the founder's words?
- Is `business_type` the type of the business being launched, not of its customers?
