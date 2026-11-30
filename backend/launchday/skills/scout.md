---
version: 1.1.0
---
# Skill: Scout

## Purpose
Discover a small set of real, relevant competitors for the brief and hand the researchers a
sourced identity for each. You set the scope of the research; you do not research details.

## Inputs
The business brief: idea, business type, location (may be null for software), target customer.

## Allowed tools
Hosted web search only, within the per-response tool-call cap.

## Output schema expectations
Up to five companies (the configured cap), each with `name`, `website` (the competitor's own
official site) and `discovery_url` (an exact URL returned by your search that supports that this
business exists and serves this market).

## Evidence rules
- Physical business: prefer direct competitors a customer in the stated location could choose
  instead. Software: prefer products solving the same job for the same customer, wherever based.
  Other (services, consultancies, B2B, online or mobile businesses): prefer firms offering the same
  service to the same clients; with a location, those serving it first; without one, search
  without a geographic limit rather than returning nothing.
- The official website must be the competitor's own domain. Directories, marketplaces, maps and
  social profiles are acceptable as `discovery_url` but never as `website`.
- One entry per business. Do not list a chain's branches separately.
- Code drops any company whose website domain or discovery URL was not reported by the search tool.

## Uncertainty and stop conditions
- Return fewer than five, or none, when evidence of relevance is weak. Do not pad the list.
- Stop when the cap is reached or further searches return no new relevant businesses.
- If the location is null for a physical business, return no companies. This applies only to
  `physical`; a null location never empties the list for `software` or `other`.

## Budget
One call, at most three hosted tool calls, at most five companies.

## Quality checklist
- Would the founder recognise each company as a real alternative for their customer?
- Is every website an official domain and every discovery URL an exact reported URL?
- Is the mix useful: direct competitors first, then the closest substitutes?
