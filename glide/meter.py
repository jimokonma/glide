"""Counts what each job costs. The totals go to usage.log, next to main.py."""
import datetime
import threading

from . import config

# Dollars per million tokens: new input, input saved for next time, input read back, output.
PRICES = {"claude-sonnet-5-5": (2, 2.5, 0.10, 10), "claude-sonnet-5-6": (2, 2.5, 0.10, 10),
          "claude-haiku-5-5": (0.10, 0.125, 0.01, 0.50), "claude-opus-5-6": (4, 5, 0.20, 20)}


def read(usage):
    """The four counts, from Claude's, OpenAI's or the Chat Completions way of writing them."""
    get = lambda box, name: (box or {}).get(name) or 0
    if "prompt_tokens" in usage:
        back = get(usage.get("prompt_tokens_details"), "cached_tokens")
        return get(usage, "prompt_tokens") - back, 0, back, get(usage, "completion_tokens")
    if "input_tokens_details" in usage:
        back = get(usage["input_tokens_details"], "cached_tokens")
        return get(usage, "input_tokens") - back, 0, back, get(usage, "output_tokens")
    return (get(usage, "input_tokens"), get(usage, "cache_creation_input_tokens"),
            get(usage, "cache_read_input_tokens"), get(usage, "output_tokens"))


class Meter:
    def __init__(self):
        self.start()

    def start(self):
        self.calls, self.sent, self.written, self.dollars, self.known = 0, 0, 0, 0.0, True

    def add(self, model, answer):
        counts = read(answer.get("usage") or {})
        self.calls += 1
        self.sent += sum(counts[:3])
        self.written += counts[3]
        price = next((PRICES[name] for name in PRICES if model.startswith(name)), None)
        if price is None:
            self.known = False
        else:
            self.dollars += sum(c * p for c, p in zip(counts, price)) / 1e6

    def line(self):
        text = "%d AI calls, %d tokens in, %d out" % (self.calls, self.sent, self.written)
        if self.known:
            text += ", about $%.4f" % self.dollars
            if config.NAIRA:
                text += " (%.2f naira)" % (self.dollars * config.NAIRA)
        return text

    def finish(self, task):
        if not self.calls:
            return
        print("  Cost: " + self.line())
        try:
            with _lock, open(config.ROOT / "usage.log", "a", encoding="utf-8") as out:
                out.write("%s | %s | %s\n" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), self.line(),
                                               " ".join(task.split())[:80]))
        except OSError as exc:
            print("Could not write usage.log:", exc)


_lock = threading.Lock()
