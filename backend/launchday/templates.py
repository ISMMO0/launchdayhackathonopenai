"""Rule-based analyst, strategist and planner used only by the demo provider.

They read the saved facts exactly like the live stages do and cite fact IDs, so the same validation
and rendering path is exercised without a model. Wording is tailored by business type; content comes
from whatever facts are stored, so injected test data produces different plans.
"""
from .models import BudgetLine, BusinessBrief, Claim, Experiment, MarketAnalysis, Option, PlanDraft, Point, Strategy


class Facts:
    def __init__(self, companies: list[dict]):
        self.companies = companies
        self.rows = [fact | {"company": c["name"]} for c in companies for fact in c["facts"]]
        self.offers = [f for f in self.rows if f["kind"] == "offering"]
        self.prices = [f for f in self.rows if f["kind"] == "price"]
        self.priced = [f for f in self.prices if (f.get("details") or {}).get("amount") is not None]
        ratings = [f for f in self.rows if f["kind"] == "rating"]
        self.scores = [f for f in ratings if (f.get("details") or {}).get("score") is not None]
        self.themes = [f for f in ratings if f not in self.scores]

    @staticmethod
    def ids(facts: list[dict]) -> list[int]:
        return [f["id"] for f in facts]

    def base(self) -> list[int]:
        """Evidence a general recommendation rests on: offers first, else everything saved."""
        return self.ids(self.offers or self.rows)

    def price_span(self) -> tuple[str, float, float, list[dict]] | None:
        by_currency: dict[str, list[dict]] = {}
        for fact in self.priced:
            by_currency.setdefault(fact["details"].get("currency") or "", []).append(fact)
        if not by_currency:
            return None
        currency, facts = max(by_currency.items(), key=lambda item: len(item[1]))
        amounts = [f["details"]["amount"] for f in facts]
        return currency, min(amounts), max(amounts), facts

    def missing(self) -> list[str]:
        out = []
        for company in self.companies:
            kinds = {f["kind"] for f in company["facts"]}
            notes = company.get("notes") or {}
            if not company["facts"]:
                out.append(f"{company['name']}: no eligible findings were saved.")
                continue
            for kind, label in (("price", "published price"), ("rating", "attributable review evidence")):
                if kind not in kinds:
                    out.append(f"{company['name']}: no {label}. {notes.get(kind, 'Nothing eligible was found.')}")
        return out


def analysis(brief: BusinessBrief, companies: list[dict]) -> MarketAnalysis:
    f = Facts(companies)
    comparisons = []
    span = f.price_span()
    if span and len(span[3]) > 1:
        currency, low, high, facts = span
        names = sorted({x["company"] for x in facts})
        comparisons.append(Point(
            text=f"Published prices in {currency} range from {low:.2f} to {high:.2f} across {len(names)} "
                 f"competitor(s) ({', '.join(names)}). Items and units differ, so compare like with like.",
            fact_ids=f.ids(facts)))
    for fact in f.priced[:4]:
        d = fact["details"]
        comparisons.append(Point(
            text=f"{fact['company']} publishes {d.get('item') or 'an item'} at {d.get('currency')} {d['amount']:.2f}"
                 f"{' ' + d['unit'] if d.get('unit') else ''}.", fact_ids=[fact["id"]]))
    if len(f.offers) > 1:
        comparisons.append(Point(
            text="Offers differ in focus: " + " / ".join(f"{x['company']}: {x['statement']}" for x in f.offers[:4])[:520],
            fact_ids=f.ids(f.offers[:4])))
    segments = [Point(text=f"{x['company']} addresses customers looking for: {x['statement']}", fact_ids=[x["id"]])
                for x in f.offers[:5]]
    signals = [Point(text=f"{x['company']}: {x['statement']}", fact_ids=[x["id"]]) for x in (f.scores + f.themes)[:6]]
    return MarketAnalysis(comparisons=comparisons, segments=segments, demand_signals=signals, conflicts=[],
                          missing_data=f.missing())


def strategy(brief: BusinessBrief, companies: list[dict], analysis: MarketAnalysis) -> Strategy:
    f = Facts(companies)
    software = brief.business_type == "software"
    friction = f.themes or f.offers
    lead = ("recurring friction points in review evidence" if f.themes else "differences in what competitors emphasise")
    gap = Point(
        text=f"Hypothesis: the saved evidence shows {lead}. A {'product' if software else 'business'} built around "
             f"\"{brief.idea}\" that removes that friction for one clearly defined customer group may be under-served. "
             "This is not proof of demand and must be tested.",
        fact_ids=f.ids(friction[:4])) if friction else None
    span = f.price_span()
    if span:
        currency, low, high, facts = span
        positioning = Point(
            text=(f"Position as the simplest option for {brief.target_customer or 'one narrow customer group'}, priced "
                  f"inside the published {currency} {low:.2f}-{high:.2f} band until willingness to pay is tested; "
                  "do not compete on breadth with the largest incumbent."),
            fact_ids=f.ids(facts))
    else:
        positioning = Point(
            text=f"Position on a specific experience for {brief.target_customer or 'one narrow customer group'} rather than "
                 "on price: no comparable published prices were saved, so a price position cannot be justified yet.",
            fact_ids=f.base()) if f.rows else None
    compete = []
    if f.themes:
        compete.append(Point(text="Make the reviewed friction point the headline promise and measure it publicly "
                                  "(for example waiting time or setup time).", fact_ids=f.ids(f.themes[:3])))
    if f.offers:
        compete.append(Point(text="Offer a narrower scope than the broadest competitor and do that part visibly better.",
                             fact_ids=f.ids(f.offers[:3])))
    if f.priced:
        compete.append(Point(text="Publish a clear price list from day one; at least one competitor has no published price.",
                             fact_ids=f.ids(f.priced[:3])))
    base = f.base()
    if software:
        options = [
            Option(name="Self-serve with transparent pricing",
                   rationale="Competitors with published plans set a price reference a self-serve signup can be compared against.",
                   conditions="Onboarding must complete without a sales call; verify with five target users before building billing.",
                   fact_ids=f.ids(f.priced) or base),
            Option(name="Integration-led distribution",
                   rationale="Reach customers inside tools they already use instead of asking them to switch suites.",
                   conditions="The target tools must expose a usable integration or marketplace; this was not researched.",
                   fact_ids=base),
            Option(name="Niche community and content",
                   rationale="A narrow customer group can be reached where it already gathers, with content about the reviewed friction.",
                   conditions="The group must be identifiable and reachable at low cost; audience size is unknown.",
                   fact_ids=f.ids(f.themes) or base),
        ] if base else []
    elif brief.business_type == "physical":
        place = brief.location or "the chosen city"
        options = [
            Option(name=f"Commuter or transit-adjacent site in {place}",
                   rationale="Suits a fast, takeaway-led format and weekday-morning demand.",
                   conditions="Counted weekday passers-by, a rent quote and permitted use must be verified; none was collected.",
                   fact_ids=base),
            Option(name=f"Residential high street in {place}",
                   rationale="Suits a sit-down format with regulars and weekend trade.",
                   conditions="Seating capacity and weekend demand must be observed on site; competitor proximity must be mapped.",
                   fact_ids=base),
            Option(name="Pop-up or shared space first",
                   rationale="Tests the offer and pricing before a lease commitment.",
                   conditions="A host venue or market pitch must be available on short terms; availability is unknown.",
                   fact_ids=base),
        ] if base else []
    else:
        options = []
    assumptions = [
        "Customers of the reviewed competitors are reachable and open to an alternative.",
        "The friction described in review evidence is frequent enough to change buying behaviour.",
        "Published prices reflect what customers actually pay (no discounts were researched).",
    ]
    if not software:
        assumptions.append("Suitable premises exist in the stated location at a viable rent; no property data was collected.")
    counter = [Point(text=f"{x['company']} already holds a strong score, which suggests many customers are satisfied: {x['statement']}",
                     fact_ids=[x["id"]]) for x in f.scores if x["details"]["score"] >= 4][:2]
    # Demo fixtures carry no real neighbourhood evidence, so the template never names specific areas.
    return Strategy(gap=gap, positioning=positioning, how_to_compete=compete, options=options, areas=[],
                    assumptions=assumptions, counterevidence=counter)


def plan(brief: BusinessBrief, companies: list[dict], analysis: MarketAnalysis, strategy: Strategy) -> PlanDraft:
    f = Facts(companies)
    software, physical = brief.business_type == "software", brief.business_type == "physical"
    base, themes, priced = f.base(), f.ids(f.themes) or f.base(), f.ids(f.priced) or f.base()
    who = brief.target_customer or "the first customer group"
    where = brief.location or ("the target market" if software else "the chosen area")

    def ev(text: str, ids: list[int]) -> Claim:
        return Claim(text=text, basis="evidence", fact_ids=ids)

    def rec(text: str, ids: list[int]) -> Claim:
        return Claim(text=text, basis="recommendation", fact_ids=ids)

    def assume(text: str) -> Claim:
        return Claim(text=text, basis="assumption", fact_ids=[])

    researched = [c for c in companies if c["facts"]]
    summary = [ev(f"{len(researched)} of {len(companies)} identified competitors have saved, sourced findings "
                  f"({len(f.rows)} facts).", f.ids(f.rows))]
    if strategy.gap:
        summary.append(rec("Test the market-gap hypothesis before committing capital: " + strategy.gap.text[:300],
                           strategy.gap.fact_ids))
    if strategy.positioning:
        summary.append(rec(strategy.positioning.text[:400], strategy.positioning.fact_ids))
    summary.append(assume("Demand, costs and timelines in this plan are not observed; each is listed as an "
                          "assumption or an open question."))
    target = [assume(f"Primary users are {who} in {where}." if brief.target_customer else
                     "No target customer was provided. Start with the group whose friction appears in the review evidence.")]
    target += [ev(f"Competitor evidence about what users experience today: {x['statement']}", [x["id"]]) for x in f.themes[:3]]
    opportunity = [rec(p.text, p.fact_ids) for p in strategy.how_to_compete[:2]]
    alternatives = [rec(f"Alternative: {o.name}. {o.rationale}", o.fact_ids) for o in strategy.options[1:]]
    span = f.price_span()
    pricing = []
    if span:
        currency, low, high, facts = span
        pricing = [
            ev(f"Published reference prices run from {currency} {low:.2f} to {currency} {high:.2f}.", f.ids(facts)),
            rec("Open with one simple published price inside that band, then test a higher price on a second offer "
                "rather than discounting.", f.ids(facts)),
            assume("Customers compare on the published headline price; this has not been verified."),
        ]
    elif base:
        pricing = [rec("No comparable published price was saved. Collect five real price points (visit, call or sign "
                       "up) before setting a price list.", base)]
    if software:
        scope = [
            rec("Build one workflow end to end for one customer group; leave suite features to the broad incumbents.", base),
            rec("Make first-run setup the core feature: a new user should reach the first useful result in one session.", themes),
            assume("An import from, or integration with, the tool the user has today is required for adoption."),
        ]
        distribution = [rec("Launch with a public pricing page and self-serve signup; add sales contact only for larger teams.", priced)]
        budget = [
            BudgetLine(category="Product build", driver="Developer time for the single core workflow and onboarding.", scenario=None),
            BudgetLine(category="Infrastructure and tooling", driver="Hosting, email/SMS delivery, monitoring, payment provider fees.", scenario=None),
            BudgetLine(category="Customer acquisition", driver="Content, community presence and any paid tests.", scenario=None),
            BudgetLine(category="Legal and compliance", driver="Terms, privacy policy, data-processing obligations for the target market.", scenario=None),
            BudgetLine(category="Support", driver="Founder time per active customer during the first 90 days.", scenario=None),
        ]
        before = [
            rec("Interview ten target users about the reviewed friction and record how they solve it today.", themes),
            rec("Publish a landing page stating the promise and the price, with a waiting list.", priced),
            rec("Build the core workflow only, and instrument time to first useful result.", base),
        ]
        week = [rec("Onboard the first waiting-list users personally and watch each first session.", themes),
                assume("Ten onboarded users in week one is enough to see the main setup blockers.")]
        d30 = [rec("Fix the top three onboarding blockers before adding features.", themes),
               rec("Run the first pricing test against the published competitor plans.", priced)]
        d60 = [rec("Ship the one integration most requested in interviews and measure activation with and without it.", base)]
        d90 = [rec("Decide to continue, narrow or stop using activation, paid conversion and retention against the targets below.", base)]
        ops = [rec("Offer same-day founder support during the first 90 days and log every question as product input.", themes),
               assume("Payment failures, deliverability and data export need a documented procedure before the first paying user.")]
        kpis = [rec("Activation: share of signups reaching the first useful result in their first session.", themes),
                rec("Paid conversion from trial or free tier at the published price.", priced),
                assume("Retention target after 60 days is to be set after the first cohort; no benchmark was researched.")]
        risks = [rec("Incumbents with broad suites can copy a narrow feature; defend with speed of setup and focus.", base),
                 assume("Platform or integration terms may limit distribution; not yet checked.")]
        experiments = [
            Experiment(name="Setup-time promise", hypothesis="Target users choose a tool that is usable in one session.",
                       method="Landing page with the promise and a waiting list; compare signup rate with a generic variant.",
                       success_metric="Signup rate of the promise variant clearly above the generic variant over two weeks.",
                       fact_ids=themes),
            Experiment(name="Price point", hypothesis="A published price inside the competitor band converts without discounts.",
                       method="Show two price points to alternating visitors and count paid starts.",
                       success_metric="At least one price point produces paying users from cold traffic.", fact_ids=priced),
            Experiment(name="Switching interview", hypothesis="Users of the reviewed tools would switch for the stated benefit.",
                       method="Ten structured interviews with current users of the competitors.",
                       success_metric="A majority name the friction unprompted and ask to try the product.", fact_ids=base),
        ]
        questions = ["How large is the reachable target group?", "Which existing tools must be integrated first?",
                     "What data-protection obligations apply in the target market?"]
    else:
        scope = [
            rec("Start with a short core offer the team can deliver consistently at peak times; add range only after week four.", base),
            rec("Design the service around the friction reviewers describe at competitors.", themes),
            assume("A limited menu or programme is enough to win repeat visits; to be tested in the first month."),
        ]
        distribution = [rec(f"Shortlist two or three premises in {where} matching the preferred option and visit each "
                            "at the hours the format depends on.", base)] if physical else []
        budget = [
            BudgetLine(category="Premises", driver="Deposit, rent, agent fees and permitted use for the chosen location type.", scenario=None),
            BudgetLine(category="Fit-out and equipment", driver="Counter, seating, core equipment; new versus second-hand.", scenario=None),
            BudgetLine(category="Opening stock and suppliers", driver="Initial inventory and supplier minimum orders.", scenario=None),
            BudgetLine(category="Licences, insurance and registration", driver="Local requirements for this business type; confirm with the local authority.", scenario=None),
            BudgetLine(category="Staff and training", driver="Hours needed to cover opening times, plus training before opening.", scenario=None),
            BudgetLine(category="Launch marketing", driver="Signage, opening offer, local listings.", scenario=None),
            BudgetLine(category="Working capital reserve", driver="Months of fixed costs to cover before break-even.", scenario=None),
        ]
        before = [
            rec("Visit each researched competitor at peak and off-peak and record queue length, seating use and prices.", base),
            rec("Check the friction reported in reviews in person before designing the service around it.", themes),
            rec("Get written quotes for every budget category and confirm local licensing with the authority.", base),
            rec("Run a pop-up or trial day to test the core offer and the opening price list.", priced),
        ]
        week = [rec("Open with the short core offer and track sales by hour to find the real peaks.", base),
                rec("Ask every customer one question about why they came and where they went before.", themes)]
        d30 = [rec("Adjust opening hours and staffing to the measured peaks.", base),
               rec("Review prices against the published competitor prices and first-month sales mix.", priced)]
        d60 = [rec("Introduce one addition to the range that customers asked for and measure repeat visits.", themes)]
        d90 = [rec("Decide on continuing, changing format or relocating using revenue per opening hour, repeat rate and margin.", base)]
        ops = [rec("Staff for speed at the measured peak; slow service is a reported weakness in this market.", themes),
               assume("Two reliable suppliers per key input are needed to avoid stock-outs.")]
        kpis = [rec("Customers and revenue per opening hour, by daypart.", base),
                rec("Average ticket compared with published competitor prices.", priced),
                rec("Share of repeat customers and waiting time at peak.", themes)]
        risks = [rec("Established competitors with strong ratings may retain regulars; differentiation must be obvious on day one.",
                     f.ids(f.scores) or base),
                 assume("Rent, fit-out cost and local rules are unknown and can change the viability of each location option.")]
        experiments = [
            Experiment(name="Trial day", hypothesis="The core offer sells at the planned price without discounts.",
                       method="One pop-up day near the preferred location type with the opening price list.",
                       success_metric="Sales cover the day's variable costs and at least a third of buyers leave a contact.",
                       fact_ids=priced),
            Experiment(name="Friction check", hypothesis="The friction reported in reviews is real and frequent.",
                       method="Timed observation at two competitors at peak, on two different days.",
                       success_metric="The friction is observed on most visits.", fact_ids=themes),
            Experiment(name="Location count", hypothesis="The preferred location type has enough relevant passers-by.",
                       method="Manual counts at each shortlisted site for one hour at the key daypart.",
                       success_metric="Counts support the sales needed per hour in the base scenario.", fact_ids=base),
        ]
        questions = [f"What are rent, lease length and permitted use for candidate premises in {where}?",
                     "Which licences and registrations apply to this business type locally?",
                     "What is measured footfall at each shortlisted site?"]
    if brief.budget:
        budget.append(BudgetLine(category="Founder's stated budget", driver="Total available as stated by the founder.",
                                 scenario=f"{brief.budget} (stated by the founder; allocation not yet estimated)"))
    else:
        questions.append("What total budget is available? No total was assumed.")
    return PlanDraft(
        executive_summary=summary, target_users=target, opportunity=opportunity, alternatives=alternatives, scope=scope,
        distribution=distribution, pricing_logic=pricing, budget=budget, before_launch=before, first_week=week,
        days_30=d30, days_60=d60, days_90=d90, experiments=experiments, operations=ops, risks=risks, kpis=kpis,
        open_questions=questions + analysis.missing_data[:4],
    )
