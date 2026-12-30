"""Doing more than one thing at a time.

Every job has its own conversation with the AI and runs beside the others. There is only one
screen, mouse and keyboard, so jobs take turns with those: while one is thinking or waiting
for a page, another one acts. Commands that need no screen simply run side by side."""
import collections
import re
import threading
import time

from . import pc

MOST = 3  # jobs at the same time


class Turns:
    """Who may use the screen now."""

    def __init__(self):
        self._lock = threading.Lock()
        self._last = None

    def take(self, who):
        """Wait for the screen and bring this job's own window back. False if the job was stopped."""
        while not self._lock.acquire(timeout=0.2):
            if who.stop_event.is_set():
                return False
        if self._last not in (None, who) and who.window:
            try:
                if who.window != pc.foreground()[0] and who.window in [w for w, _ in pc.list_windows()]:
                    pc.focus(who.window)
                    time.sleep(0.25)
            except Exception as exc:
                print("Could not go back to the window of this job:", exc)
        return True

    def give(self, who):
        try:
            who.window = pc.foreground()[0] or who.window
        except Exception:
            pass
        self._last = who
        self._lock.release()


class Job:
    def __init__(self, text, source):
        self.text, self.source, self.agent, self.waited = text, source, None, False


class Jobs:
    def __init__(self, new_agent, quick, on_start, on_done, on_change):
        """new_agent() makes a worker. quick(text, agent) answers simple commands without the AI.
        on_start(job), on_done(job, reply) and on_change() keep the window up to date."""
        self.new_agent, self.quick = new_agent, quick
        self.on_start, self.on_done, self.on_change = on_start, on_done, on_change
        self.running, self.waiting, self._idle = [], collections.deque(), []
        self._lock = threading.RLock()
        self._placing = threading.Lock()  # one new command is sorted out at a time, in order

    # ---------- a new command ----------
    def add(self, text, source):
        threading.Thread(target=self._add, args=(text, source), daemon=True).start()

    def _add(self, text, source):
        with self._placing:
            with self._lock:
                running = list(self.running)
            if not running:
                self.start(text, source)
                return
            worker = self._worker()
            try:
                how, number = worker.decide(text, [job.text for job in running])
            except Exception as exc:
                print("Could not decide, so it waits its turn:", exc)
                how, number = "after", 1
            finally:
                self._rest(worker)
            job = running[min(max(number, 1), len(running)) - 1]
            print("  (new command while busy: %s%s)" % (how, " job %d" % number if how in ("change", "stop") else ""))
            if how == "nothing":
                return
            if how == "stop":
                job.agent.stop_event.set()
            elif how == "change" and job in self.running:
                job.agent.notes.append(text)
                self.on_done(None, "Okay, I will change that.", source)
            elif how == "together" and self.start(text, source):
                pass
            else:
                with self._lock:
                    if self.running:
                        self.waiting.append((text, source))
                        self.on_done(None, "I will do that right after this.", source)
                        return
                self.start(text, source)

    def start(self, text, source):
        """Begin at once. False if enough is going on already."""
        with self._lock:
            if len(self.running) >= MOST:
                return False
            job = Job(text, source)
            job.agent = self._worker()
            self.running.append(job)
        threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return True

    def _run(self, job):
        agent = job.agent
        agent.stop_event.clear()
        agent.notes.clear()
        agent.window = None
        agent.others = lambda: [j.text for j in list(self.running) if j is not job]
        agent.desktop.start_task = lambda text: self.start(text, job.source)
        self.on_start(job)
        try:
            reply = self.quick(job.text, agent) or agent.run(job.text, job.source)
        except Exception as exc:
            reply = "Error: %s" % exc
        with self._lock:
            self.running.remove(job)
            self._rest(agent)
            following = self.waiting.popleft() if self.waiting and not self.running else None
            if following:
                self.start(*following)
        self.on_done(job, reply, job.source)
        self.on_change()

    # ---------- workers ----------
    def _worker(self):
        with self._lock:
            return self._idle.pop() if self._idle else self.new_agent()

    def _rest(self, agent):
        with self._lock:
            self._idle.append(agent)

    def first(self):
        """Have one worker ready before the first command."""
        worker = self._worker()
        self._rest(worker)
        return worker

    def reload(self):
        with self._lock:
            for agent in self._idle:
                agent.reload()

    # ---------- stopping ----------
    def stop(self):
        with self._lock:
            self.waiting.clear()
            for job in self.running:
                job.agent.stop_event.set()

    def close(self):
        with self._lock:
            for agent in [job.agent for job in self.running] + self._idle:
                agent.stop_event.set()
                agent.desktop.close()

    def names(self):
        return [job.text for job in list(self.running)]


DECIDE = """You sort commands for an assistant that controls one computer. It is already doing these jobs:
{jobs}

The user just said: "{text}"

Answer with one line only:
TOGETHER if it is a separate job that can go on at the same time. This is the normal case, also when both need the screen, because they take turns.
CHANGE n if it corrects, adds to, or answers something about job n.
STOP n if the user wants job n to stop.
AFTER if it needs the result of a running job, or would spoil it, for example using the screen during a timed game or a full screen film, shutting down, or closing an app a job is using.
NOTHING if it is clearly not a command, for example talking to someone else in the room."""


def read_decision(text):
    found = re.search(r"\b(TOGETHER|CHANGE|STOP|AFTER|NOTHING)\b\D{0,8}(\d+)?", text.upper())
    return (found.group(1).lower(), int(found.group(2) or 1)) if found else ("after", 1)
