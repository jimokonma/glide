"""The AI behind Glide. Put in a key from any of these companies and Glide works the same.

The rest of Glide always speaks one format (Claude's). The classes here translate it for the
others: OpenAI and Grok use the Responses format, Gemini, OpenRouter and most other services
(also ones on your own computer) use the Chat Completions format."""
import json
import urllib.parse

from .claude import ApiError, Block, Claude, Link

# address, how to talk to it, name of the key in .env, model for hard jobs, model for quick jobs
PROVIDERS = {
    "claude": ("Claude (Anthropic)", "https://api.anthropic.com/v1", "claude", "ANTHROPIC_API_KEY",
               "claude-sonnet-5-5", "claude-haiku-5-5"),
    "openai": ("OpenAI (GPT)", "https://api.openai.com/v1", "responses", "OPENAI_API_KEY",
               "gpt-6.2-sol", "gpt-6-luna"),
    "gemini": ("Gemini (Google)", "https://generativelanguage.googleapis.com/v1beta/openai", "chat",
               "GEMINI_API_KEY", "gemini-3.8-flash", "gemini-3.8-flash"),
    "grok": ("Grok (xAI)", "https://api.grok.com/v1", "responses", "XAI_API_KEY", "grok-4.7", "grok-4.7"),
    "openrouter": ("OpenRouter (many models)", "https://openrouter.ai/api/v1", "chat", "OPENROUTER_API_KEY",
                   "openrouter/auto", "openrouter/auto"),
    "custom": ("Other (OpenAI compatible)", "", "chat", "GLIDE_CUSTOM_KEY", "", ""),
}


def guess(key):
    """Which company a key belongs to, from how it starts. None if it could be several."""
    for start, name in (("sk-ant-", "claude"), ("sk-or-", "openrouter"), ("sk-proj-", "openai"),
                        ("sk-svcacct-", "openai"), ("AIza", "gemini"), ("AQ.", "gemini"), ("xai-", "grok")):
        if key.strip().startswith(start):
            return name
    return None


def connect_to(provider, key, address=""):
    _label, base, way, *_ = PROVIDERS[provider]
    base = (address or base).rstrip("/")
    if way == "claude":
        return Claude(key)
    return (Responses if way == "responses" else Chat)(key, base)


def models(provider, key, address=""):
    """The models this key may use. Free to ask, so it doubles as a test of the key."""
    data = connect_to(provider, key, address).get("/models")
    names = [str(m.get("id", "")).removeprefix("models/") for m in data.get("data") or []]
    return [n for n in names if n]


def _text(content):
    if isinstance(content, str):
        return content
    return "\n".join(p["text"] for p in content if p.get("type") == "text")


def _pictures(content):
    if isinstance(content, str):
        return []
    return ["data:%s;base64,%s" % (p["source"]["media_type"], p["source"]["data"])
            for p in content if p.get("type") == "image"]


def _args(text):
    try:
        found = json.loads(text or "{}")
        return found if isinstance(found, dict) else {}
    except ValueError:
        return {}


class _Other(Link):
    """What the non-Claude services share."""

    def __init__(self, key, base):
        at = urllib.parse.urlsplit(base)
        if at.scheme not in ("http", "https") or not at.hostname:
            raise ApiError("The address of the AI service must start with https://")
        secure = at.scheme == "https"
        if not secure and at.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ApiError("Use an https:// address, so your key is not sent in the open.")
        super().__init__(at.hostname, at.port or (443 if secure else 80), secure,
                         {"authorization": "Bearer " + key} if key else {})
        self.path = at.path.rstrip("/")

    def get(self, path):
        return self.send("GET", self.path + path)

    @staticmethod
    def _native(blocks):
        """The reply exactly as the service wrote it, if we still have it."""
        return next((b["data"] for b in blocks if b.get("type") == "native"), None)


class Responses(_Other):
    def create(self, model, messages, tools, system, max_tokens=16000, output_config=None, **_claude_only):
        items = []
        for msg in messages:
            content = msg["content"]
            if msg["role"] == "assistant":
                items += self._native(content) or [{"role": "assistant", "content": _text(content) or "(continuing)"}]
                continue
            if isinstance(content, str):
                items.append({"role": "user", "content": content})
                continue
            plain = [p for p in content if p.get("type") != "tool_result"]
            for part in (p for p in content if p.get("type") == "tool_result"):
                body, shots = part.get("content", ""), _pictures(part.get("content", ""))
                out = _text(body)
                if part.get("is_error"):
                    out = "ERROR: " + out
                items.append({"type": "function_call_output", "call_id": part["tool_use_id"],
                              "output": [{"type": "input_text", "text": out or "Done."}]
                              + [{"type": "input_image", "image_url": s} for s in shots] if shots else out or "Done."})
            if plain:
                items.append({"role": "user", "content": [{"type": "input_text", "text": _text(plain)}]
                              + [{"type": "input_image", "image_url": s} for s in _pictures(plain)]})
        ask = {"model": model, "instructions": _text(system), "input": items, "max_output_tokens": max_tokens,
               "store": False, "tools": [{"type": "function", "name": t["name"], "description": t["description"],
                                          "parameters": t["input_schema"], "strict": False} for t in tools]}
        if not tools:
            del ask["tools"]
        if output_config:
            ask["reasoning"] = {"effort": output_config["effort"]}
        got = self.send("POST", self.path + "/responses", ask)
        output = got.get("output") or []
        blocks, refused = [], False
        for item in output:
            if item.get("type") == "message":
                for part in item.get("content") or []:
                    refused = refused or part.get("type") == "refusal"
                    blocks.append(Block(type="text", text=part.get("text") or part.get("refusal") or ""))
            elif item.get("type") == "function_call":
                blocks.append(Block(type="tool_use", id=item["call_id"], name=item["name"],
                                    input=_args(item.get("arguments"))))
        blocks.append(Block(type="native", data=output))
        return Block(content=blocks, stop_reason="refusal" if refused else "end_turn", usage=got.get("usage") or {})


class Chat(_Other):
    def create(self, model, messages, tools, system, max_tokens=16000, output_config=None, **_claude_only):
        out = [{"role": "system", "content": _text(system)}]
        for msg in messages:
            content = msg["content"]
            if msg["role"] == "assistant":
                out.append(self._native(content) or {"role": "assistant", "content": _text(content) or "(continuing)"})
                continue
            if isinstance(content, str):
                out.append({"role": "user", "content": content})
                continue
            shots = []
            plain = [p for p in content if p.get("type") != "tool_result"]
            for part in (p for p in content if p.get("type") == "tool_result"):
                text = _text(part.get("content", "")) or "Done."
                out.append({"role": "tool", "tool_call_id": part["tool_use_id"],
                            "content": ("ERROR: " if part.get("is_error") else "") + text})
                shots += _pictures(part.get("content", ""))
            if shots:  # this format only allows words in a tool result, so pictures follow right after
                out.append({"role": "user", "content": [{"type": "text", "text": "The screen after that:"}]
                            + [{"type": "image_url", "image_url": {"url": s}} for s in shots]})
            if plain:
                out.append({"role": "user", "content": [{"type": "text", "text": _text(plain)}]
                            + [{"type": "image_url", "image_url": {"url": s}} for s in _pictures(plain)]})
        ask = {"model": model, "messages": out, "max_tokens": max_tokens,
               "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["input_schema"]}} for t in tools]}
        if not tools:
            del ask["tools"]
        if output_config:
            ask["reasoning_effort"] = output_config["effort"]
        got = self.send("POST", self.path + "/chat/completions", ask)
        if not got.get("choices"):
            raise ApiError("The AI service sent an empty answer. %s" % str(got.get("error") or "")[:200])
        said = got["choices"][0]["message"]
        blocks = [Block(type="text", text=said["content"])] if isinstance(said.get("content"), str) else []
        for n, call in enumerate(said.get("tool_calls") or []):
            call["id"] = call.get("id") or "call_%d_%d" % (len(messages), n)
            blocks.append(Block(type="tool_use", id=call["id"], name=call["function"]["name"],
                                input=_args(call["function"].get("arguments"))))
        # Kept whole: Gemini hides a signature in each call and refuses the next step without it.
        keep = {k: v for k, v in said.items() if k in ("content", "tool_calls", "extra_content", "reasoning_details")}
        blocks.append(Block(type="native", data={"role": "assistant", "content": None, **keep}))
        return Block(content=blocks, stop_reason="refusal" if said.get("refusal") else "end_turn",
                     usage=got.get("usage") or {})
