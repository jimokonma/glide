"""Instant answers for very common commands, with no call to the AI at all.

Anything not matched here goes to the AI as normal.
"""
import re
import urllib.parse

FILLER = re.compile(r"(?i)^(please\s+|can you\s+|could you\s+|hey\s+claude,?\s*|claude,?\s*)+")

QUICK = re.compile(r"(?i)(search|look up|find|youtube|google|open|launch|start)\b")


def _clean(text):
    t = FILLER.sub("", text.strip()).strip()
    return t.rstrip(".!? ")


def try_handle(text, agent):
    """Return a reply if handled, otherwise None."""
    if not QUICK.match(_clean(text)) or not agent.turns.take(agent):
        return None
    try:
        return _handle(text, agent.desktop)
    finally:
        agent.turns.give(agent)


def _handle(text, desktop):
    t = _clean(text)
    q = urllib.parse.quote_plus

    m = (re.fullmatch(r"(?i)(?:search|look up|find)\s+(?:on\s+)?youtube\s+for\s+(.+)", t)
         or re.fullmatch(r"(?i)(?:search|look up|find|search for)\s+(.+?)\s+on\s+youtube", t)
         or re.fullmatch(r"(?i)youtube\s+(?:search\s+)?(.+)", t))
    if m:
        words = m.group(1)
        desktop._browse("https://www.youtube.com/results?search_query=" + q(words))
        return "Searching YouTube for %s." % words

    m = (re.fullmatch(r"(?i)(?:google|search google for|search the web for|search the internet for)\s+(.+)", t))
    if m:
        desktop._browse("https://www.google.com/search?q=" + q(m.group(1)))
        return "Searching Google for %s." % m.group(1)

    m = re.fullmatch(r"(?i)(?:open|launch|start)\s+(?:the\s+|my\s+)?([\w .+&'-]{1,40}?)(?:\s+app)?", t)
    if m:
        name = m.group(1).strip()
        # Leave anything that sounds like a file, folder or a vague request to the AI.
        if re.search(r"(?i)\b(a|an|some|any|file|folder|movie|video|song|document|last|recent|it|that|this)\b",
                     name):
            return None
        msg = desktop.try_open(name)
        if msg:
            return msg + "."
    return None
