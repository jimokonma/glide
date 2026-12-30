"""The Settings window: which AI to use, its key, and a few words about you."""
import threading

from . import brains, config, pc

BG, FIELD, LINE, TEXT, DIM = "#0b0e13", "#161c25", "#2b3645", "#eef4fa", "#8d9bad"
GOOD, BAD, BLUE = "#7fe0b0", "#ffb0a6", "#2f73f0"
EFFORTS = (("Quickest", "low"), ("Balanced", "medium"), ("Most careful", "high"))
ABOUT_HINT = ("Your city, your work, your sizes, the airlines and shops you like, how you want things done. "
              "Leave out passwords and card details.")


class Settings:
    def __init__(self, root, scale, on_saved, floor=None):
        import tkinter as tk
        import tkinter.font as tkfont
        from tkinter import ttk
        self.tk, self.on_saved, self.floor = tk, on_saved, floor  # floor: where the Glide bar starts
        px = self.px = lambda n: int(round(n * scale))
        self.keys = {name: _saved_key(name) for name in brains.PROVIDERS}
        self.provider = config.PROVIDER
        self._news = None  # filled by the key check, which runs beside the window

        w = self.window = tk.Toplevel(root, bg=BG)
        w.withdraw()
        w.title("Glide settings")
        font = lambda size, weight="normal": tkfont.Font(root=root, family=pc.FONT, size=-px(size), weight=weight)
        self.body, self.small, self.head = font(15), font(13), font(20, "bold")
        style = ttk.Style(w)
        style.theme_use("clam")
        style.configure("Glide.TCombobox", fieldbackground=FIELD, background=FIELD, foreground=TEXT, arrowcolor=TEXT,
                        bordercolor=LINE, lightcolor=FIELD, darkcolor=FIELD, insertcolor=TEXT, padding=px(6),
                        selectbackground=FIELD, selectforeground=TEXT)
        style.map("Glide.TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)],
                  bordercolor=[("focus", BLUE)])
        for option, value in (("background", FIELD), ("foreground", TEXT), ("selectBackground", BLUE),
                              ("selectForeground", "#ffffff"), ("font", self.body)):
            w.option_add("*TCombobox*Listbox." + option, value)

        page = self.page = tk.Frame(w, bg=BG, padx=px(28), pady=px(16))
        page.pack(fill="both", expand=True)
        page.columnconfigure((0, 1), weight=1, uniform="half")
        self.row = 0
        self._title("The AI Glide uses")
        self.company = self._choice("Company", [p[0] for p in brains.PROVIDERS.values()], both=True)
        self.company.bind("<<ComboboxSelected>>", self._company_picked)
        self.key = self._entry("API key", both=True, show="*")
        self.key.bind("<KeyRelease>", self._key_typed)
        self.address_label, self.address = self._entry("Web address of the service", both=True, keep_label=True)
        self.smart = self._choice("Model for hard jobs", [], free=True, column=0)
        self.fast = self._choice("Model for quick jobs", [], free=True, column=1)
        self.effort = self._choice("How it thinks", [e[0] for e in EFFORTS], column=0)
        self.speak = tk.BooleanVar(w, config.SPEAK_REPLIES)
        tk.Checkbutton(page, text="Say replies out loud", variable=self.speak, bg=BG, fg=TEXT, selectcolor=FIELD,
                       activebackground=BG, activeforeground=TEXT, font=self.body, highlightthickness=0, bd=0
                       ).grid(row=self.row - 1, column=1, sticky="w", padx=(px(16), 0))

        self._title("About you")
        self.name = self._entry("Your name", both=True)
        self._label("What should Glide know about you?", both=True)
        box = self.about = tk.Text(page, height=4, width=10, wrap="word", bg=FIELD, fg=TEXT, insertbackground=TEXT,
                                   relief="flat", font=self.body, highlightthickness=1, highlightbackground=LINE,
                                   highlightcolor=BLUE, padx=px(10), pady=px(8), undo=True)
        box.grid(row=self.row, column=0, columnspan=2, sticky="ew")
        box.bind("<Tab>", lambda e: (e.widget.tk_focusNext().focus(), "break")[1])
        self.row += 1
        self._label(ABOUT_HINT, both=True, color=DIM, above=4)

        # Fixed at the bottom, so Save is always in view, also on a small screen.
        foot = tk.Frame(w, bg=BG, padx=px(28))
        foot.pack(side="bottom", fill="x", before=page, pady=(0, px(20)))
        self.note = tk.Label(foot, bg=BG, fg=DIM, font=self.small, anchor="w", justify="left", wraplength=px(500))
        self.note.pack(fill="x", pady=(0, px(12)))
        buttons = tk.Frame(foot, bg=BG)
        buttons.pack(fill="x")
        self._button(buttons, "Save", self.save, BLUE, "#ffffff").pack(side="right")
        self._button(buttons, "Check key", self.check, FIELD, TEXT).pack(side="right", padx=px(10))
        self._button(buttons, "Cancel", self.close, BG, DIM).pack(side="left")

        self.name.insert(0, "" if config.USER_NAME == "the user" else config.USER_NAME)
        self.about.insert("1.0", config.ABOUT)
        self.address.insert(0, config.ADDRESS)
        self.effort.set(next((e[0] for e in EFFORTS if e[1] == config.EFFORT), EFFORTS[0][0]))
        self._show_company(config.SMART_MODEL, config.FAST_MODEL)
        self.tell("Your key is saved only on this computer. What you say, the box above and pictures of "
                  "your screen go to the company you choose, so that it can help you.")
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda _e: self.close())
        self._fit()
        w.minsize(px(460), px(420))
        w.attributes("-topmost", True)  # above the Glide bar, which is always on top too
        w.deiconify()
        w.lift()
        w.focus_force()
        (self.name if config.ready() else self.key).focus_set()

    # ---------- building blocks ----------
    def _label(self, text, column=0, both=False, color=TEXT, above=9):
        label = self.tk.Label(self.page, text=text, bg=BG, fg=color, font=self.small, anchor="w", justify="left",
                              wraplength=self.px(500 if both else 240))
        label.grid(row=self.row, column=column, columnspan=2 if both else 1, sticky="ew",
                   pady=(self.px(above), self.px(4)), padx=(self.px(8) if column else 0, 0))
        self.row += 1
        return label

    def _title(self, text):
        self.tk.Label(self.page, text=text, bg=BG, fg=TEXT, font=self.head, anchor="w").grid(
            row=self.row, column=0, columnspan=2, sticky="ew", pady=(self.px(16) if self.row else 0, 0))
        self.row += 1

    def _place(self, widget, column, both):
        gap = self.px(8)
        widget.grid(row=self.row, column=column, columnspan=2 if both else 1, sticky="ew",
                    padx=0 if both else (0, gap) if column == 0 else (gap, 0))
        self.row += 1

    def _entry(self, text, both=False, keep_label=False, show=""):
        label = self._label(text, both=both)
        entry = self.tk.Entry(self.page, bg=FIELD, fg=TEXT, insertbackground=TEXT, relief="flat", font=self.body,
                              show=show, highlightthickness=1, highlightbackground=LINE, highlightcolor=BLUE)
        self._place(entry, 0, both)
        entry.grid_configure(ipady=self.px(6))
        return (label, entry) if keep_label else entry

    def _choice(self, text, values, both=False, column=0, free=False):
        from tkinter import ttk
        if column == 1:
            self.row -= 2  # beside the one before
        self._label(text, column, both)
        box = ttk.Combobox(self.page, values=values, style="Glide.TCombobox", font=self.body,
                           state="normal" if free else "readonly")
        self._place(box, column, both)
        return box

    def _button(self, parent, text, action, back, ink):
        # A label, because macOS ignores the colours of its own buttons.
        b = self.tk.Label(parent, text=text, bg=back, fg=ink, font=self.body, padx=self.px(18), pady=self.px(8),
                          cursor="hand2", takefocus=1, highlightthickness=1, highlightbackground=back,
                          highlightcolor=TEXT)
        for event in ("<Button-1>", "<Return>", "<space>"):
            b.bind(event, lambda _e: action())
        return b

    # ---------- behaviour ----------
    def _fit(self):
        """As tall as it needs to be, and above the Glide bar when there is room."""
        w, px = self.window, self.px
        w.update_idletasks()
        tall, title = w.winfo_screenheight(), px(34)
        wide, high = px(560), min(w.winfo_reqheight(), tall - px(80))
        top = (tall - high) // 2 - px(30)
        if self.floor:
            top = min(top, self.floor - px(14) - title - high)
        w.geometry("%dx%d+%d+%d" % (wide, high, (w.winfo_screenwidth() - wide) // 2, max(px(4), top)))

    def tell(self, text, color=DIM):
        self.note.configure(text=text, fg=color)

    def _show_company(self, smart="", fast=""):
        row = brains.PROVIDERS[self.provider]
        self.company.set(row[0])
        self.key.delete(0, "end")
        self.key.insert(0, self.keys[self.provider])
        for box, value in ((self.smart, smart or row[4]), (self.fast, fast or row[5])):
            box.set(value)
            box.configure(values=sorted({v for v in row[4:6] if v}))
        for part in (self.address_label, self.address):
            part.grid() if self.provider == "custom" else part.grid_remove()
        if self.window.winfo_viewable():
            self._fit()

    def _company_picked(self, _event=None):
        self.keys[self.provider] = self.key.get().strip()
        self.provider = list(brains.PROVIDERS)[self.company.current()]
        self.company.selection_clear()
        self._show_company()

    def _key_typed(self, _event=None):
        """Pasting a key picks the right company by itself."""
        key = self.key.get().strip()
        owner = brains.guess(key)
        if owner and owner != self.provider and self.provider != "custom":
            self.keys[self.provider] = _saved_key(self.provider)
            self.provider, self.keys[owner] = owner, key
            self._show_company()
            self.tell("That is a key for %s, so I switched to it." % brains.PROVIDERS[owner][0], GOOD)

    def check(self):
        if self._news == "busy":
            return
        self.tell("Checking the key...")
        self._news = "busy"
        ask = (self.provider, self.key.get().strip(), self.address.get().strip())

        def go():
            try:
                self._news = ("ok", brains.models(*ask))
            except Exception as exc:
                self._news = ("bad", str(exc)[:220])
        threading.Thread(target=go, daemon=True).start()
        self._wait()

    def _wait(self):
        if not self.window.winfo_exists():
            return
        if self._news == "busy":
            self.window.after(120, self._wait)
            return
        (how, what), self._news = self._news, None
        if how == "bad":
            self.tell("The key did not work. " + what, BAD)
            return
        for box in (self.smart, self.fast):
            box.configure(values=sorted(what))
        missing = [m for m in {self.smart.get().strip(), self.fast.get().strip()} if m and what and m not in what]
        if missing:
            self.tell("The key works, but it does not list %s. Pick a model from the list." % missing[0], BAD)
        else:
            self.tell("The key works. %d models to choose from." % len(what), GOOD)

    def save(self):
        clean = lambda text: " ".join(text.split())
        key, address = clean(self.key.get()), clean(self.address.get())
        smart = clean(self.smart.get())
        if not key and self.provider != "custom":
            self.tell("Paste your API key first.", BAD)
            return
        if self.provider == "custom" and not (address and smart):
            self.tell("This one needs the web address of the service and the name of a model.", BAD)
            return
        try:
            brains.connect_to(self.provider, key, address)  # only checks that the address makes sense
        except Exception as exc:
            self.tell(str(exc), BAD)
            return
        about = self.about.get("1.0", "end").strip()
        if len(about) > config.ABOUT_LIMIT:
            self.tell("What you wrote about yourself is %d letters too long." % (len(about) - config.ABOUT_LIMIT), BAD)
            return
        changes = {"GLIDE_PROVIDER": self.provider, brains.PROVIDERS[self.provider][3]: key,
                   "GLIDE_SMART_MODEL": smart, "GLIDE_FAST_MODEL": clean(self.fast.get()),
                   "GLIDE_EFFORT": dict(EFFORTS)[self.effort.get()], "GLIDE_USER_NAME": clean(self.name.get()),
                   "GLIDE_SPEAK_REPLIES": "true" if self.speak.get() else "false"}
        if self.provider == "custom":
            changes["GLIDE_CUSTOM_URL"] = address
        try:
            config.ABOUT_FILE.write_text(about + "\n", encoding="utf-8")
            config.save_env(changes)
        except OSError as exc:
            self.tell("Could not save: %s" % exc, BAD)
            return
        self.close()
        self.on_saved()

    def close(self):
        self.window.destroy()


def _saved_key(name):
    import os
    return os.getenv(brains.PROVIDERS[name][3], "").strip()
