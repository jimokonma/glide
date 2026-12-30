"""A small, direct connection to the Claude API. The official library is excellent but
takes close to a minute to load on some Windows laptops; this loads at once and keeps
one connection open, so each step starts faster too."""
import http.client
import json
import ssl
import threading
import time
import urllib.parse
import urllib.request

HOST = "api.anthropic.com"


class ApiError(Exception):
    pass


class Block(dict):
    """A piece of a reply. Works as a dictionary and as block.name."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


class Link:
    """One open connection to an AI service, with retries."""

    def __init__(self, host, port=443, secure=True, headers=None):
        self.host, self.port, self.secure, self.headers = host, port, secure, headers or {}
        self._link = None
        self._lock = threading.Lock()

    def connect(self):
        """Open the connection early, so the first command does not wait for it."""
        if self._link is not None:
            return self._link
        if not self.secure:
            link = http.client.HTTPConnection(self.host, self.port, timeout=300)
        else:
            context = ssl.create_default_context()
            proxy = "" if urllib.request.proxy_bypass(self.host) else urllib.request.getproxies().get("https", "")
            if proxy:
                p = urllib.parse.urlsplit(proxy if "//" in proxy else "http://" + proxy)
                link = http.client.HTTPSConnection(p.hostname, p.port or 8080, timeout=300, context=context)
                link.set_tunnel(self.host, self.port)
            else:
                link = http.client.HTTPSConnection(self.host, self.port, timeout=300, context=context)
        link.connect()
        self._link = link
        return link

    def _drop(self):
        if self._link is not None:
            self._link.close()
            self._link = None

    def send(self, method, path, request=None):
        body = json.dumps(request).encode("utf-8") if request is not None else None
        headers = {"content-type": "application/json", **self.headers}
        with self._lock:
            for attempt in range(4):
                last = attempt == 3
                try:
                    link = self.connect()
                    link.request(method, path, body, headers)
                    reply = link.getresponse()
                    data = reply.read()
                except (OSError, http.client.HTTPException) as exc:
                    self._drop()  # an idle connection was closed, or the internet dropped
                    if last:
                        raise ApiError("I could not reach the AI service. Check the internet connection. (%s)" % exc) from exc
                    time.sleep(0.2 if attempt == 0 else attempt * 1.5)
                    continue
                if reply.status == 200:
                    return json.loads(data)
                if reply.status in (408, 409, 429) or reply.status >= 500:
                    if not last:
                        try:
                            pause = float(reply.getheader("retry-after") or 0)
                        except ValueError:
                            pause = 0
                        time.sleep(min(max(pause, 1.0 * 2 ** attempt), 30))
                        continue
                try:
                    said = json.loads(data)
                    said = said[0] if isinstance(said, list) else said  # Gemini wraps errors in a list
                    text = said["error"]["message"] if isinstance(said["error"], dict) else said["error"]
                except (ValueError, KeyError, TypeError, IndexError):
                    text = data[:300].decode("utf-8", "replace")
                raise ApiError("%d %s" % (reply.status, text))


class Claude(Link):
    def __init__(self, key, host=HOST, port=443, secure=True):
        super().__init__(host, port, secure, {"x-api-key": key, "anthropic-version": "2023-06-01"})

    def get(self, path):
        return self.send("GET", "/v1" + path)

    def create(self, **request):
        if not request.get("tools"):
            request.pop("tools", None)
        answer = self.send("POST", "/v1/messages", request)
        answer["content"] = [Block(b) for b in answer["content"]]
        return Block(answer)
