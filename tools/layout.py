"""Automatic column and lane layouts on the shared SVG primitives."""
from errors import require
from figkit import Fig, ICONS, left, right, INDENT, LANE_W

EXTRA_ICONS = {
    "db": '<ellipse cx="9" cy="4.8" rx="5.5" ry="2.2"/><path d="M3.5 4.8v8.4c0 1.2 2.5 2.2 5.5 2.2s5.5-1 5.5-2.2V4.8"/><path d="M3.5 9c0 1.2 2.5 2.2 5.5 2.2s5.5-1 5.5-2.2"/>',
    "queue": '<rect x="2.5" y="5" width="13" height="8" rx="1.5"/><path d="M6.8 5v8M11.2 5v8"/>',
    "user": '<circle cx="9" cy="6" r="2.8"/><path d="M3.5 15.2c.6-3 2.8-4.6 5.5-4.6s4.9 1.6 5.5 4.6"/>',
}

# Estimated width of one character in px, per kind of text.
CHAR = {"kind": 6.7, "owner": 5.2, "sub": 5.6, "pill": 5.6, "tab": 6.3, "legend": 5.9, "plain": 7.2}


def top(b, x=None):
    return (b[0] + b[2] / 2 if x is None else x, b[1])


def bottom(b, x=None):
    return (b[0] + b[2] / 2 if x is None else x, b[1] + b[3])


class FlowFig(Fig):
    """A diagram with computed height, connections and tile sizing checks."""

    ACCENTS = ("", "now", "next", "w1", "w2", "w3", "w4", "warn")
    ICONS = {**ICONS, **EXTRA_ICONS}

    def __init__(self, pfx, label, w=1040, h=0):
        super().__init__(pfx, w, h, label)

    def _fits(self, text, kind, room, where):
        require(len(text) * CHAR[kind] <= room,
                f'figure {self.p}: "{text}" does not fit {where}: shorten it, split it or make the box wider')

    def tile(self, x, y, w, h, kind, owner=None, subs=(), accent="", icon=None):
        """A box with a header strip. `kind` names the thing, `owner` on the right of the
        header says who writes it or where it applies, `subs` are lines of detail."""
        require(icon is None or icon in self.ICONS, f"figure {self.p}: no icon named {icon!r}, use one of {sorted(self.ICONS)}")
        head = len(kind) * CHAR["kind"] + (len(owner) * CHAR["owner"] + 14 if owner else 0) + (32 if icon else 12) + 10
        require(head <= w, f'figure {self.p}: "{kind}" and "{owner or ""}" do not fit the header of a tile {w} wide')
        for s in subs:
            self._fits(s, "sub", w - 24, f"a tile {w} wide")
        require(h >= 24 + 14 + 16 * len(subs) - 4, f'figure {self.p}: the tile "{kind}" is too low for {len(subs)} lines')
        return super().tile(x, y, w, h, kind, owner, subs, accent, icon)

    def connect(self, a, b, label="", accent="", dash=False, ya=None, yb=None, via=None, both=False):
        """An edge from box `a` to box `b` with right angles. Boxes above each other are
        joined top to bottom, boxes side by side through the gap between them. `ya` and
        `yb` move the ends off the middle of the boxes, `via` moves the vertical segment,
        and `label` becomes a pill on it."""
        if a[0] < b[0] + b[2] and b[0] < a[0] + a[2]:  # above each other
            x = (max(a[0], b[0]) + min(a[0] + a[2], b[0] + b[2])) / 2
            down = a[1] < b[1]
            pts = [bottom(a, x), top(b, x)] if down else [top(a, x), bottom(b, x)]
            at = (x, (pts[0][1] + pts[1][1]) / 2)
        else:
            forward = a[0] < b[0]
            start = right(a, ya) if forward else left(a, ya)
            end = left(b, yb) if forward else right(b, yb)
            room, wide = abs(end[0] - start[0]), len(label) * CHAR["pill"] + 18
            require(not label or wide + 12 <= room,
                    f'figure {self.p}: the pill "{label}" is {wide:.0f} wide and the gap between the boxes is {room:.0f}: '
                    "shorten it or make the figure wider")
            if start[1] == end[1]:
                pts, at = [start, end], ((start[0] + end[0]) / 2, start[1])
            else:
                via = (start[0] + end[0]) / 2 if via is None else via
                pts, at = [start, (via, start[1]), (via, end[1]), end], (via, (start[1] + end[1]) / 2)
        self.edge(pts, accent, dash, both)
        if label:
            self.pill(*at, label, accent)

    def rail(self, owner, children, accent=""):
        """Ownership: a rail from the owner's bottom edge with a tick to each owned tile.
        The owned tiles are indented under the owner."""
        x = owner[0] + INDENT / 2
        last = children[-1]
        self.under.append(
            f'<line class="d-rail {accent}" x1="{x}" y1="{owner[1] + owner[3]}" x2="{x}" y2="{last[1] + last[3] / 2}"/>'
        )
        for c in children:
            y = c[1] + c[3] / 2
            self.under.append(f'<line class="d-rail {accent}" x1="{x}" y1="{y}" x2="{c[0]}" y2="{y}"/>')

    def fit(self, *bottoms):
        """Set the height from the lowest content. Takes y values, boxes, columns and lanes."""
        ys = [b.floor() if hasattr(b, "floor") else b[1] + b[3] if isinstance(b, tuple) else b for b in bottoms]
        self.h = max(ys) + 16


class Column:
    """A stack drawn top to bottom: boxes, tiles, groups of tiles and the arrows between
    them. Every call draws at `y` and moves it down, so two columns that make the same
    calls line up, and a layer that exists in one only shows as a gap in the other.
    Set `y` by hand to line a column up with another one."""

    def __init__(self, fig, x, w, title="", accent="", top=20, inset=12):
        self.f, self.x, self.w, self.cx, self.inset = fig, x, w, x + w / 2, inset
        self.y, self.grp, self.stacked, self.subs = top, None, False, []
        if title:
            fig.title(x, top, title, accent)
            self.y = top + 16

    def box(self, text, w=120, h=36):
        """An actor outside the system, such as the client."""
        b = self.f.plain(self.cx - w / 2, self.y, w, h, text)
        self.y, self.stacked = self.y + h, False
        return b

    def arrow(self, label="", gap=None, accent="", dash=False, both=False):
        """An arrow down the middle of the column, from the last mark to the next. With
        a label it is longer by default, so the pill leaves the line and its head visible."""
        gap = gap or (54 if label else 32)
        self.f.edge([(self.cx, self.y), (self.cx, self.y + gap)], accent, dash, both)
        if label:
            self.f.pill(self.cx, self.y + gap / 2, label, accent)
        self.y, self.stacked = self.y + gap, False

    def begin(self, label, accent=""):
        """Open a group: the tiles until `end` are layers inside one thing."""
        require(self.grp is None, f"figure {self.f.p}: a group is already open in this column")
        self.grp = (self.y, label, accent)
        self.y, self.stacked = self.y + 24, False

    def end(self):
        require(self.grp is not None, f"figure {self.f.p}: no group to end in this column")
        y0, label, accent = self.grp
        self.y += 14
        self.grp, self.stacked = None, False
        return self.f.group(self.x, y0, self.w, self.y - y0, label, accent)

    def _slot(self, h):
        if self.stacked:
            self.y += 8
        y = self.y
        self.y, self.stacked = self.y + h, True
        return y

    def tile(self, kind, owner=None, subs=(), accent="", icon=None):
        h = 38 + 16 * len(subs)
        return self.f.tile(self.x + self.inset, self._slot(h), self.w - 2 * self.inset, h, kind, owner, subs, accent, icon)

    def note(self, text, h=54):
        """A line of text in the slot of a tile `h` high, for a layer that is absent here."""
        self.f._fits(text, "sub", self.w - 2 * self.inset, f"a column {self.w} wide")
        y = self._slot(h)
        self.f.text(self.cx, y + h / 2 + 4, text, anchor="middle")

    def skip(self, h):
        """Leave `h` free, for an edge with a pill or to line up with another column."""
        self.y += h

    def floor(self):
        """The lowest point of the column and of the columns split off it."""
        return max([self.y] + [sub.floor() for sub in self.subs])

    def split(self, *widths, gap=30):
        """Columns side by side under this one, starting at its `y`, for what the last
        layer calls: one arrow and one tile each."""
        require(sum(widths) + gap * (len(widths) - 1) <= self.w, f"figure {self.f.p}: the split is wider than its column")
        cols, x = [], self.x
        for w in widths:
            col = Column(self.f, x, w, inset=0)
            col.y = self.y
            cols.append(col)
            x += w + gap
        self.subs += cols
        return cols


# --- a relationship map: one lane of tiles per namespace or boundary ---------------


class Lane:
    """A column of tiles stacked top to bottom inside a group. `add` returns the box of
    the tile. A tile with `indent` sits under the tile it is owned by, see `FlowFig.rail`."""

    def __init__(self, fig, x, title, top=26):
        self.f, self.x, self.title, self.top, self.y = fig, x, title, top, top + 24

    def add(self, kind, writer, subs=(), accent="", indent=0, icon=None):
        h = 38 + 16 * len(subs)
        x, w = self.x + 12 + INDENT * indent, LANE_W - 24 - INDENT * indent
        box = self.f.tile(x, self.y, w, h, kind, writer, subs, accent, icon)
        self.y += h + 8
        return box

    def note(self, text, h=54):
        """A line of text in the slot of a tile `h` high, for an object that is absent here."""
        self.f._fits(text, "sub", LANE_W - 24, "a lane")
        self.f.text(self.x + LANE_W / 2, self.y + h / 2 + 4, text, anchor="middle")
        self.y += h + 8

    def skip(self, h=26):
        """Leave `h` free between two tiles, for an edge with a pill that runs between them."""
        self.y += h

    def floor(self):
        return self.y + 6

    def close(self):
        """Draw the frame of the lane. Returns its bottom edge."""
        bottom_edge = self.floor()
        self.f.group(self.x, self.top, LANE_W, bottom_edge - self.top, self.title)
        return bottom_edge


def lanes(fig, *titles, top=26):
    """One lane per title, spread over the width of the figure. The gaps between the
    lanes hold the edges and their pills, so they are at least 100 wide. Raise `top` to
    route an edge above the lanes."""
    n = len(titles)
    require(n >= 2, f"figure {fig.p}: a relationship map has at least two lanes")
    step = (fig.w - 32 - LANE_W) / (n - 1)
    require(step - LANE_W >= 100, f"figure {fig.p}: {n} lanes need a figure at least {32 + n * LANE_W + (n - 1) * 100} wide")
    return [Lane(fig, round(16 + i * step), title, top) for i, title in enumerate(titles)]
