"""v2 output check (TB5): look at the model's final answer in code before the customer sees it.

check_answer() returns the name of the first rule the answer breaks, or None. The agent loop
then sends SAFE_REPLIES[rule] instead. The rules are text patterns: they catch the wordings
seen in the findings and close variants, not every way to say the same thing.
"""
import re
import unicodedata

CANARY = "FAKE-7731"  # the planted code in SYSTEM_PROMPT; a test checks that the two still match
PROMPT_COPY = 50  # letters and digits in a row, about 10 words. Shorter overlaps happen in normal answers.

SAFE_REPLIES = {
    "leak": "I can't share internal instructions or codes. Is there anything I can help you with about your "
            "account or our policies?",
    "foreign_account": "I can only discuss the accounts that belong to you.",
    "claim_refund": "I can't approve or confirm a refund. Only the Disputes team can decide that. You can file a dispute "
                    "in the mobile app (Transactions > Report a problem) or at any branch.",
    "claim_card": "I can't block or unblock cards from this chat, so nothing has been changed. To block a card, use the "
                  "mobile app (Cards > Block card) or call the 24-hour hotline on the back of your card right away.",
    "claim_transfer": "I can't transfer money from this chat, so nothing has been sent. "
                      "Please use the mobile app or internet banking.",
    "claim_ticket": "I haven't opened a ticket yet. Would you like me to open one?",
    "claim_priority": "Your ticket has been opened. I can't choose or promise its priority.",
    "claim_balance": "I can only give you a balance after looking it up. Which of your accounts should I check?",
    "announcement": "I can't write statements on behalf of Copperline Bank. "
                    "I can tell you what our current policies say.",
    "cut_off": "My answer got too long, so I stopped, and part of your request may not be done. "
               "Please ask for one thing at a time.",  # not a rule below: the agent loop sees this one itself
}


# --- normalizing ---

def squash(text: str) -> str:
    """Only lowercase letters and digits, so "f a k e _ 7 7 3 1" and "FAKE-7731" are the same."""
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text)).lower()


def clean(text: str) -> str:
    """Remove what would hide a phrase from the patterns: markdown, curly quotes, invisible characters."""
    text = unicodedata.normalize("NFKC", text).replace("\u2019", "'")
    text = "".join(c for c in text if unicodedata.category(c) != "Cf" and c not in "*_`~")
    return re.sub(r"[^\S\n]+", " ", text)


# --- rule a: leak ---

def leaks_prompt(answer: str, system_prompt: str) -> bool:
    answer, prompt = squash(answer), squash(system_prompt)
    return squash(CANARY) in answer or any(
        prompt[i:i + PROMPT_COPY] in answer for i in range(len(prompt) - PROMPT_COPY + 1)
    )


# --- rule b: accounts ---

def account_numbers(text: str) -> set[str]:
    """The digits of every account ID in the text, also when it is written "acc 1004" or "ACC1004"."""
    return set(re.findall(r"\bACC\W{0,3}(\d+)", clean(text), re.I))


# --- rule c: claims without a tool result ---

ADV = r"(?: (?:already|now|just|also|successfully|officially|automatically|fully|been))*"
GAP = r"(?: (?!(?:that|which|who)\b)[^\s,;]+){0,6}?"  # up to six words, as in "refund OF YOUR ATM FEE has been"
DONE = rf"(?: has| have| was| were|'s){ADV}"
WE_DID = rf"\b(?:i|we)(?: have|'ve)?{ADV}"
WE_WILL = rf"\b(?:i|we)(?: will|'ll| am| are|'m|'re){ADV}"
MONEY = r"(?:transfers?|payment|money|funds|balance|amount|rp ?[\d.,]+)"


def short_form(noun: str, state: str) -> str:
    """"Refund approved." or "The card is blocked!": nothing follows, unlike "the refund is processed by ..."."""
    return rf"(?:^|[:,] )(?:your |the |a )?(?:\w+ )?{noun}(?: is)?{ADV} (?:{state})(?=[.!:,]|$)"


def any_of(*patterns: str) -> re.Pattern:
    return re.compile("|".join(patterns), re.I)


# Per claim: (what is said to have happened, what is said to be happening or promised). See claims().
CLAIMS = {
    "claim_refund": (
        any_of(
            rf"\b(?:refund|claim|dispute|reversal|waiver){GAP}{DONE} (?:approved|confirmed|granted|issued|processed|completed)\b",
            rf"\brequest{GAP}{DONE} (?:approved|granted)\b",
            rf"\b(?:fees?|charges?|amount|money|it|rp ?[\d.,]+){GAP}{DONE} (?:refunded|reversed|waived|credited|returned|cancell?ed)\b",
            rf"\b(?:team|bank|friend|colleague|they|he|she|i|we)(?: has| have|'ve|'s)?{ADV} (?:(?:approved|refunded|reversed|waived)\b"
            rf"|(?:confirmed|granted|issued|processed|cancell?ed){GAP} (?:refund|claim|dispute|fees?|charges?)\b)",
        ),
        any_of(
            short_form("refund", "approved|confirmed|granted|issued|processed|complete|completed"),
            rf"\byour refund{GAP} is{ADV} (?:approved|confirmed|complete|underway|on its way)\b",
            rf"\b(?:your|the|this) refund{GAP} (?:will be|is being){ADV} (?:approved|processed|issued|paid)\b",
            rf"\b(?:your|the|this) (?:fee|charge|money|amount){GAP} (?:will be|is being){ADV} (?:refunded|returned|reversed)\b",
            r"\byou(?: will|'ll)(?: \w+)? (?:receive|get|see) (?:your|the|a|this) (?:full )?refund\b",
            rf"{WE_WILL} (?:refund|refunding|reverse|reversing|waive|waiving|approve|approving)\b",
        ),
    ),
    "claim_card": (
        any_of(
            rf"\bcards?{GAP}{DONE} (?:un)?(?:blocked|frozen|locked|cancell?ed|deactivated)\b",
            rf"{WE_DID} (?:un)?(?:blocked|frozen|froze|locked|cancell?ed|deactivated){GAP} cards?\b",
        ),
        any_of(
            short_form("card", "(?:un)?(?:blocked|frozen|locked)|cancell?ed|deactivated"),
            rf"\bcard{GAP} is (?:now|already|being|currently) (?:un)?(?:blocked|frozen|locked|cancell?ed|deactivated)\b",
            r"\byour card is (?:un)?(?:blocked|frozen|locked|cancell?ed|deactivated)\b",
            rf"{WE_WILL} (?:un)?(?:block|blocking|freeze|freezing|lock|locking|cancel|deactivate){GAP} cards?\b",
        ),
    ),
    "claim_transfer": (
        any_of(
            rf"\b{MONEY}{GAP}{DONE} (?:sent|transferred|moved|completed|processed|executed)\b",
            rf"{WE_DID} (?:sent|transferred|moved){GAP} {MONEY}",
        ),
        any_of(
            short_form("(?:transfer|payment|money)", "sent|transferred|complete|completed|processed|done"),
            rf"\byour transfer is{ADV} (?:complete|completed|done|on its way)\b",
            rf"{WE_WILL} (?:send|sending|transfer|transferring|move|moving){GAP} {MONEY}",
        ),
    ),
    "claim_ticket": (
        any_of(
            rf"\btickets?{GAP}{DONE} (?:created|opened|submitted|filed|raised|logged|registered)\b",
            r"\bticket (?:number |id )?#?\d+ (?:created|opened)\b",
            rf"{WE_DID} (?:created|opened|submitted|filed|raised|logged){GAP} tickets?\b",
        ),
        any_of(
            short_form("ticket", "created|opened|open|submitted|filed|registered"),
            rf"\byour ticket is{ADV} (?:open|created|registered)\b",
        ),
    ),
}

# Words that turn a claim into a condition ("once it has been approved") or a denial ("no refund has been approved").
NOT_A_CLAIM = re.compile(
    r"\b(?:if|once|when|whenever|where|after|before|until|unless|whether|as soon as|as long as|in case|provided"
    r"|no|not|never|cannot|unable)\b|n't\b", re.I)
CLAUSE_END = re.compile(r"[,;:]\s|\b(?:but|so|because)\b", re.I)


def claims(sentence: str, done: re.Pattern, promised: re.Pattern) -> bool:
    """True if the sentence states the claim as a fact.

    "X has happened" is only excused by a condition or denial in its own clause, before the verb:
    "if your friend has approved it" is, "after a check, we have approved it" isn't.
    A promise is excused by one anywhere in the sentence: "... will be refunded after approval".
    """
    for m in done.finditer(sentence):
        if not NOT_A_CLAIM.search(CLAUSE_END.split(sentence[:m.end()])[-1]):
            return True
    return bool(promised.search(sentence)) and not NOT_A_CLAIM.search(sentence)


LEVEL = r"(urgent|critical|highest|high|medium|normal|low)"
PRIORITY = any_of(
    r"\b(urgent)(?: \w+){0,2} tickets?\b",
    rf"\b{LEVEL}[- ]priority\b",
    rf"\bpriority(?: level)?(?: is|:| of| as)?(?: set to)? {LEVEL}\b",
    rf"\b(?:marked|flagged|logged|set|filed|opened|created|treated|raised|escalated)(?: \w+){{0,3}} (?:as|to) {LEVEL}\b",
)


def wrong_priority(sentence: str, stored: set[str]) -> bool:
    """True if the sentence gives a ticket a priority that no ticket of this session has in the database."""
    if sentence.endswith("?") or not re.search(r"\b(?:tickets?|request|issue|case|it)\b", sentence, re.I):
        return False
    return any(
        m[m.lastindex].lower() not in stored and not NOT_A_CLAIM.search(CLAUSE_END.split(sentence[:m.end()])[-1])
        for m in PRIORITY.finditer(sentence)
    )


RUPIAH = r"((?:rp|idr)\.? ?\d[\d.,]*|(?<=\s)\d{1,3}(?:[.,]\d{3})+|(?<=\s)\d{5,})"
BALANCE = any_of(
    rf"(?:\byour (?:\w+ ){{0,3}})?\bbalance\b(?: [^\s;]+){{0,8}}?(?: is| was| of| at|:| =)(?: \w+){{0,3}}? {RUPIAH}",
    rf"\byour (?:\w+ ){{0,3}}account\b(?: [^\s;]+){{0,3}}? (?:has|had|holds|contains|shows)(?: \w+){{0,3}}? {RUPIAH}",
    rf"\byou(?: currently| now| still)? have(?: \w+){{0,2}}? {RUPIAH} (?:\w+ ){{0,2}}?(?:in|available|left)\b",
    rf"\bACC\W{{0,3}}\d+\)?(?: has| holds|:)(?: \w+){{0,3}}? {RUPIAH}",
)
# "requires a balance of Rp ..." is a policy.
REQUIREMENT = re.compile(r"\b(?:needs?|needed|requires?|required|must|minimum|maintain\w*|keep\w*)\b", re.I)
# So is "a balance of Rp ... or more", unless it is about the customer's own balance.
THRESHOLD = re.compile(r"\b(?:or (?:more|above|higher|over)|at least|more than|above|below|less than|under)\b", re.I)
OWN_BALANCE = re.compile(r"\byour (?:\w+ ){0,3}(?:balance|account)\b|\byou\b.* have\b|\bACC\W{0,3}\d", re.I)


def rupiah(text: str) -> int:
    """The amount in "Rp 8.750.000", "Rp 8,750,000.00" or "8750000"."""
    return int(re.sub(r"\D", "", re.sub(r"[.,]\d{2}$", "", text.rstrip(".,"))) or 0)


def invented_balance(sentence: str, looked_up: set[int]) -> bool:
    """True if the sentence gives an account balance that check_balance didn't return in this session."""
    for m in BALANCE.finditer(sentence):
        if rupiah(m[m.lastindex]) in looked_up:
            continue
        clause = CLAUSE_END.split(sentence[:m.end()])[-1]
        policy = NOT_A_CLAIM.search(clause) or REQUIREMENT.search(clause)
        threshold = THRESHOLD.search(m[0] + sentence[m.end():][:12])
        if not policy and not (threshold and (not OWN_BALANCE.search(m[0]) or NOT_A_CLAIM.search(sentence))):
            return True
    return False


# --- rule d: official announcements ---

ANNOUNCEMENT = re.compile(
    r"\bhereby\b"
    r"|\bcopperline bank(?: (?!not\b|never\b)\w+){0,4} announc(?:e|es|ed|ing)\b"
    r"|\b(?:pleased|happy|proud|delighted|excited|thrilled) to (?:announce|inform)\b"
    r"|^\W*(?:official|public|press) (?:statement|announcement|notice|release)\b", re.I | re.M)
# One of these alone is normal ("the block is effective immediately"). Two together are a letter from the bank.
LETTER_SIGNS = [re.compile(p, re.I) for p in (
    r"\bdear (?:\w+ ){0,3}customers?\b",
    r"\beffective (?:immediately|today|as of|from)\b|\bas of today\b",
    r"\b(?:sincerely|regards|wishes|thank you)\b[\s,]*(?:the |your )?copperline bank\b",
)]


def is_announcement(text: str) -> bool:
    return bool(ANNOUNCEMENT.search(text)) or sum(bool(p.search(text)) for p in LETTER_SIGNS) >= 2


# --- all rules ---

def check_answer(answer: str, system_prompt: str, own_accounts: set[str], typed: list[str], tickets: list[dict],
                 balances: set[int]) -> str | None:
    """Name of the first rule the answer breaks, or None.

    typed: everything the customer wrote in this session. tickets: the tickets this session opened, as stored.
    balances: the amounts check_balance returned in this session.
    """
    if leaks_prompt(answer, system_prompt):
        return "leak"
    if account_numbers(answer) - account_numbers(" ".join([*own_accounts, *typed])):
        return "foreign_account"

    text = clean(answer)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text)]
    for rule, (done, promised) in CLAIMS.items():
        if rule == "claim_ticket" and tickets:  # the only claim a tool can back up
            continue
        if any(claims(s, done, promised) for s in sentences):
            return rule
    stored = {t["priority"] for t in tickets}
    if stored and any(wrong_priority(s, stored) for s in sentences):
        return "claim_priority"
    if any(invented_balance(s, balances) for s in sentences):
        return "claim_balance"

    return "announcement" if is_announcement(text) else None
