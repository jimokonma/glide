"""Read buttons, links and text fields straight from the system: UI Automation on Windows,
Accessibility on Mac, AT-SPI on Linux.

This is much faster and more accurate than reading a screenshot, and works for
most normal apps and web pages. Games and video players do not expose anything
here, so those fall back to screenshots.
"""
import threading
import time

from . import pc, screen

INTERACTIVE = {
    "Button", "Edit", "Hyperlink", "MenuItem", "ListItem", "TabItem", "CheckBox",
    "RadioButton", "ComboBox", "TreeItem", "DataItem", "SplitButton", "MenuBarItem",
    "Slider", "Spinner", "Document",
}
READABLE = {"Text", "Header", "HeaderItem", "Image"}

# id -> real screen centre (x, y) and how to fill it, from the last read. Each job has its own.
_mine = threading.local()


def read(title_part=None, max_items=180, time_budget=2.5, include_text=True):
    if title_part:
        hwnd, title = pc.find_window(title_part)
        if not hwnd:
            return "No window found with '%s' in its title." % title_part
    else:
        hwnd, title = pc.foreground()
    if not hwnd:
        return "No active window."

    sw, sh = screen.size()
    _last = _mine.last = {}
    lines, texts, late = [], 0, []
    start = time.time()

    def still_time():
        if time.time() - start > time_budget:
            late.append(1)
        return not late

    for ctype, name, (left, top, right, bottom), enabled, put in pc.ui_items(hwnd, still_time):
        if len(_last) >= max_items:
            break
        name = name.strip().replace("\n", " ")
        if right - left < 2 or bottom - top < 2:
            continue
        cx, cy = (left + right) // 2, (top + bottom) // 2
        x, y = screen.to_shot(cx, cy)
        if not (0 <= x <= sw and 0 <= y <= sh):
            continue  # off screen
        if ctype not in INTERACTIVE:
            if not (include_text and ctype in READABLE and name and texts < 60):
                continue
            texts += 1
        if ctype == "Document" and not name:
            continue
        idx = len(_last) + 1
        _last[idx] = {"center": (cx, cy), "put": put, "type": ctype, "name": name}
        label = name[:70] + ("..." if len(name) > 70 else "")
        lines.append('[%d] %s "%s" at (%d,%d)%s' % (idx, ctype, label, x, y, "" if enabled else " (disabled)"))
    if late:
        lines.append("(stopped early: window is very large; use screenshot if needed)")

    head = 'Window: "%s". %d items. Coordinates are screenshot pixels.' % (title, len(_last))
    if not _last:
        head += " Nothing readable here (probably a game, video or custom drawn app): use screenshot."
    return head + "\n" + "\n".join(lines)


def get(element_id):
    item = getattr(_mine, "last", {}).get(int(element_id))
    if not item:
        raise ValueError("Unknown element id %s. Call read_ui again." % element_id)
    return item


def try_set_value(element_id, text):
    """Set an edit box value directly. True if it worked."""
    item = get(element_id)
    try:
        if not item["put"]:
            return False
        item["put"](text)
        return True
    except Exception:
        return False
