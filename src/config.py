"""Settings in one place: folders, models and limits."""

from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
KNOWLEDGE = PROJECT / "knowledge"
DECKS = PROJECT / "data" / "decks"
WORK = PROJECT / "work"
OUTPUTS = PROJECT / "outputs"

MODELS = {"sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5", "haiku": "claude-haiku-5-5"}

# Opus only for stage 1, where the investment thesis is brainstormed. Sonnet
# carries out everything else, and Haiku does the one very simple task.
# "--model" on the command line overrides all of them for one run.
STAGE_MODELS = {
    "extract": "opus",    # stage 1: read the deck, form the thesis
    "basics": "sonnet",   # older saved readings only: company basics for the result page
    "rank": "sonnet",     # before stage 2: which claims matter
    "research": "sonnet",  # stage 2: uses the most tokens by far
    "verify": "sonnet",   # a second reader for every claim about to be called wrong
    "draft": "sonnet",    # stage 3: the structured report both pages are made from
    "check": "sonnet",    # stage 4: grade against the checklist
    "revise": "sonnet",   # stage 4: apply the listed fixes
    "fit": "sonnet",      # stage 5: compare with the investor's profile
    "fund": "sonnet",     # setup: read the investor's website
    "criteria": "haiku",  # setup: turn their paragraph into criteria
}

# Stop a call that passes this much usage, measured at API prices in US dollars.
# In subscription mode nothing is billed, but it still protects the plan's limits.
MAX_USD_PER_CALL = 2.00

# Stop a whole deck at about this much, whichever stage it is in. Claude checks
# its spending after each reply, so a run can end slightly above it.
MAX_USD_PER_DECK = 5.00

# The research agent stops at whichever of these comes first.
RESEARCH_MAX_SEARCHES = 40
RESEARCH_MIN_SEARCHES = 15  # fewer than this, with items unsettled, isn't real research
RESEARCH_RECORD_EVERY = 8  # searches allowed before it must save what it found
# Pages that count are ones opened and then cited: one for every two questions public sources
# could answer, and never more than this many.
RESEARCH_MIN_PAGES = 10
RESEARCH_MAX_TURNS = 50  # one turn = one reply from Claude, which can use several tools
RESEARCH_MAX_USD = 3.00
# After the main research, our code gives each checkable item with no opened page its own short
# pass. These searches are held back from the main agent so the passes have some left.
RESEARCH_FOCUS_RESERVE = 14
FOCUS_SEARCHES = 2
FOCUS_TURNS = 8
FOCUS_MAX_USD = 0.30
# A deck that claims no or few competitors always gets one longer search for them.
COMPETITOR_SEARCHES = 5
COMPETITOR_MIN_SEARCHES = 3  # by product, by customer, by geography
COMPETITOR_TURNS = 12
COMPETITOR_MAX_USD = 0.50
# No further pass starts once this little is left of the deck's cap, so the report can be written.
KEEP_FOR_REPORT_USD = 1.50


class StageError(RuntimeError):
    """A stage can't continue, so the run stops with a plain-English message.

    If Claude had already done some work, `usage` holds its tokens and cost, so
    the run log is complete even when a run fails.
    """

    def __init__(self, message, usage=None):
        super().__init__(message)
        self.usage = usage
