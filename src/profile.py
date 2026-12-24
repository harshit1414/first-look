"""The investor's profile: who they are, what they look for, how they score deals.

It is filled in once on the page and kept in profile.json on this Mac. Nothing
comes pre-filled. Only the scoring criteria reach the main memo; everything else
is used after it, to answer "does it fit you?".
"""

import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, model_validator

from src.config import PROJECT, StageError

PROFILE_FILE = PROJECT / "profile.json"


class Criterion(BaseModel):
    name: str = Field(max_length=40)
    meaning: str = Field(max_length=300)


class Company(BaseModel):
    name: str
    what: str = ""


def criteria(**meanings):
    return [Criterion(name=name, meaning=meaning) for name, meaning in meanings.items()]


# What a 1, a 3 and a 5 look like, so every deck is scored against the same yardstick.
YARDSTICKS = {
    "4T": {
        "TAM": ("Niche or shrinking market. No clear buyer budget.", "Large market, but this product reaches only a slice of it.", "Large, growing, and buyers already pay for this."),
        "Team": ("Key skills missing and no plan to add them.", "Core skills present, one important gap.", "Has built and run this before, at scale."),
        "Tech": ("Idea or early lab work (TRL 1 to 3).", "Works in the lab or a small pilot (TRL 4 to 6).", "Proven at customer scale (TRL 7+), with a protected edge."),
        "Timing": ("Needs a policy or price shift that may not come.", "Tailwinds exist but are years away.", "Buyers, policy and costs line up now."),
    },
    "Classic": {
        "Team": ("Key skills missing and no plan to add them.", "Core skills present, one important gap.", "Has built and run this before, at scale."),
        "Market": ("Niche or shrinking. No clear buyer budget.", "Large market, but only a slice is reachable.", "Large, growing, and buyers already pay for this."),
        "Product": ("Little better than today's options, or easy to copy.", "Better on one point that matters; defence unclear.", "Clearly better and hard to copy."),
        "Traction": ("No evidence that anyone wants it.", "Pilots or letters of interest, mostly unpaid.", "Paying customers who come back, growing."),
    },
    "OUTSIDE-IMPACTS": {
        "Opportunity": ("Weak on most of idea, market, value, competition and timing.", "Attractive on some points, open on others.", "Strong on nearly all, with outside evidence."),
        "Uncertainties": ("A main risk could end the company and can't be managed now.", "Main risks are known; some have no plan yet.", "Main risks are known, with a credible plan for each."),
        "Team": ("Key skills missing and no plan to add them.", "Core skills present, one important gap.", "Has built and run this before, at scale."),
        "Strategy": ("Pricing, sales route and model don't fit the opportunity.", "Sensible on paper, not yet shown to work.", "Working in the market already."),
        "Investment": ("Cash needs are unclear or can't be met.", "Needs are clear; later money is uncertain.", "Clear, stageable, with believable sources."),
        "Deal": ("Ask or terms don't make sense.", "Plausible, but terms are missing.", "Ask, valuation and use of funds hang together."),
        "Exit": ("No believable buyer or listing route.", "Likely buyers, no comparable exits.", "Named buyers and comparable exits."),
    },
}


def yardstick(criterion):
    """(1, 3, 5) descriptions for a criterion of the investor's own."""
    return (f"Fails the bar. {criterion.meaning}: no.", "Plausible, but rests on the company's claims alone.",
            f"Strong independent evidence. {criterion.meaning}.")


FRAMEWORKS = {
    "4T": {
        "explanation": "TAM, Team, Tech, Timing: Is the market big, the team right, the tech defensible, and the timing right?",
        "criteria": criteria(
            TAM="Enough buyers who will pay, in a market that is getting bigger",
            Team="The founders know this field, cover each other's gaps and can hire well",
            Tech="It does the job, can be made at volume and is hard for established firms to match",
            Timing="Something outside the company makes now the moment, and the money to get there exists",
        ),
    },
    "OUTSIDE-IMPACTS": {
        "explanation": "Opportunity broken into Idea, Market, Potential, Acceptance, Competition, Timing, Speed; then Uncertainties, Team, Strategy, Investment, Deal, Exit",
        "criteria": criteria(
            Opportunity="Idea, market, potential, acceptance, competition, timing and speed taken together",
            Uncertainties="The main risks are known and manageable at this stage",
            Team="Capable, or fixable with a clear hire",
            Strategy="Pricing, distribution and business model fit the opportunity",
            Investment="Cash needs are clear, can be met, and can be staged",
            Deal="The ask and terms make sense, if stated",
            Exit="Believable buyers or an IPO path",
        ),
    },
    "Classic": {
        "explanation": "Team, Market, Product, Traction: the standard early-stage VC screen",
        "criteria": criteria(
            Team="Founders with the skills and drive to build this",
            Market="Big and growing, with customers who will pay",
            Product="Clearly better than today's options and hard to copy",
            Traction="Evidence of real demand: revenue, users, pilots or orders",
        ),
    },
    "Your own": {
        "explanation": "paste a short paragraph on how you evaluate deals",
        "criteria": [],
    },
}


class FundDraft(BaseModel):
    """What can be read from a fund's website or document."""
    investor: str = Field("", description="Name of the fund or investor")
    investor_type: str = Field("", description="For example: seed VC, angel, family office")
    stage: str = ""
    cheque_size: str = ""
    geography: str = ""
    sectors_in: str = Field("", description="Sectors they invest in")
    sectors_out: str = Field("", description="Sectors they say they avoid")
    thesis: str = Field("", description="Two or three sentences on what they believe")
    dealbreakers: list[str] = Field([], description="Hard rules they state, such as 'no hardware'")
    portfolio: list[Company] = []


class Profile(FundDraft):
    framework: Literal["4T", "OUTSIDE-IMPACTS", "Classic", "Your own"]
    own_text: str = Field("", max_length=4000)
    own_criteria: list[Criterion] = []
    top_criteria: list[str] = Field([], max_length=2)

    @model_validator(mode="after")
    def tidy(self):
        self.dealbreakers = [d.strip() for d in self.dealbreakers if d.strip()][:10]
        self.portfolio = [c for c in self.portfolio if c.name.strip()]
        self.top_criteria = [c for c in self.top_criteria if c in [x.name for x in self.scoring()]]
        return self

    def scoring(self):
        """The criteria this investor scores deals on."""
        return self.own_criteria if self.framework == "Your own" else FRAMEWORKS[self.framework]["criteria"]

    def yardsticks(self):
        """{criterion: (weak, plausible, strong)} for the score table."""
        known = YARDSTICKS.get(self.framework, {})
        return {c.name: known.get(c.name) or yardstick(c) for c in self.scoring()}

    def scoring_text(self):
        lines = [f"- {c.name}: {c.meaning}" for c in self.scoring()]
        if self.top_criteria:
            lines.append(f"This investor cares most about: {' and '.join(self.top_criteria)}.")
        return "\n".join(lines)

    def fit_text(self, company):
        """Everything that decides fit, without the company itself in the portfolio."""
        data = self.model_dump(include=set(FundDraft.model_fields))
        first_word = re.split(r"\W+", company.lower().strip())[0]
        data["portfolio"] = [
            c for c in data["portfolio"] if not first_word or not c["name"].lower().startswith(first_word)
        ]
        return data


def load():
    """The saved profile, or None if setup hasn't been done."""
    try:
        return Profile.model_validate_json(PROFILE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        return None


def require():
    if profile := load():
        return profile
    raise StageError("Set up your investor profile on the First Look page first.")


def save(profile):
    PROFILE_FILE.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
