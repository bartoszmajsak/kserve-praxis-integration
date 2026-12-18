"""Convert the body of a page to GitHub-flavoured Markdown.

It knows the elements the pages use and nothing else. Markup it does not know stops
the build, because the alternative is content that goes missing without notice.
"""
import html
import re
from html.parser import HTMLParser

from errors import BuildError, require

FIGURE = "#figure"  # the node a `<!-- figure: NAME -->` comment becomes
PLACEHOLDER = re.compile(r"figure:\s*([a-z0-9-]+)")
WRAPPERS = {"div", "section", "header", "figure"}  # layout only, their children are rendered in place
DECORATIVE = {"chips", "chip", "stroke"}  # legend swatches drawn with CSS
# Spans that only change how their text is laid out or marked: a status label with a mark
# in front of it, a step of a scenario and its keyword. The text stands on its own.
MARKED = {"cov", "step", "k"}


class Node:
    def __init__(self, tag, attrs=(), line=0):
        self.tag, self.attrs, self.line, self.children = tag, dict(attrs), line, []

    @property
    def classes(self):
        return set((self.attrs.get("class") or "").split())

    def elements(self):
        """Child elements. Text between them has to be whitespace."""
        for child in self.children:
            if isinstance(child, Node):
                yield child
            elif child.strip():
                raise unknown(self, f"text directly inside <{self.tag}>: {child.strip()[:40]!r}")


def unknown(node, what=None):
    return BuildError(f"line {node.line}: the Markdown converter does not handle {what or f'<{node.tag}> here'}")


def children(node, *tags):
    """The child elements of `node`, which all have to be one of `tags`."""
    for child in node.elements():
        if child.tag not in tags:
            raise unknown(child, f"<{child.tag}> inside <{node.tag}>")
        yield child


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.open = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.getpos()[0])
        self.open[-1].children.append(node)
        self.open.append(node)

    def handle_endtag(self, tag):
        node = self.open[-1]
        require(node.tag == tag, f"line {self.getpos()[0]}: </{tag}> does not close <{node.tag}> from line {node.line}")
        self.open.pop()

    def handle_data(self, data):
        self.open[-1].children.append(data)

    def handle_comment(self, data):
        m = PLACEHOLDER.fullmatch(data.strip())
        if m:
            self.open[-1].children.append(Node(FIGURE, {"name": m.group(1)}, self.getpos()[0]))


def escape(text):
    """Escape what Markdown would read as markup in running text."""
    text = re.sub(r"([\\`*_\[\]<])", r"\\\1", text)
    return re.sub(r"&(?=#?\w+;)", "&amp;", text)


def code(text):
    text = " ".join(text.split())
    fence = "`"
    while fence in text:
        fence += "`"
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def inline(node):
    parts = []
    for child in node.children:
        if isinstance(child, str):
            parts.append(escape(child))
        elif child.tag == "code":
            if any(isinstance(part, Node) for part in child.children):
                raise unknown(child, "markup inside <code>")
            parts.append(code("".join(child.children)))
        elif child.tag == "a":
            href = child.attrs.get("href", "")
            page, sep, fragment = href.partition("#")
            # The interactive YAML tabs share one comparison in the static edition.
            if fragment in {"scoped-policy", "forwarding-route"}:
                fragment = "optional-routing-policy" if fragment == "scoped-policy" else "follow-the-references"
                href = page + sep + fragment
            if re.fullmatch(r"[a-z0-9-]+\.html", page):
                href = page.removesuffix(".html") + ".md" + sep + fragment
            parts.append(f"[{inline(child)}]({href})")
        elif child.tag == "strong":
            parts.append(f"**{inline(child)}**")
        elif child.tag == "span" and child.classes & DECORATIVE:
            continue
        elif child.tag == "span" and (not child.classes or child.classes & MARKED):
            parts.append(inline(child))
        else:
            raise unknown(child, f"<{child.tag}> inside <{node.tag}>")
    return " ".join("".join(parts).split())


def exchange(node):
    """Write both directions explicitly when the visual layout is unavailable."""
    left, labels, right = children(node, "strong", "span")
    result = []
    for item in children(labels, "span"):
        label = inline(item)
        reverse = label.startswith("←")
        require(reverse or label.endswith("→"), f"line {item.line}: missing direction")
        sender, receiver = (right, left) if reverse else (left, right)
        description = label.strip("←→ ")
        result.append(f"- **{inline(sender)}** → **{inline(receiver)}** ({description})")
    return "\n".join(result)


def block_start(text):
    """Escape a first character that would turn a paragraph or a list item into a
    heading, a quote or a nested list."""
    text = re.sub(r"^(#{1,6}|[-+>])(?=\s|$)", r"\\\1", text)
    return re.sub(r"^(\d+)([.)])(?=\s|$)", r"\1\\\2", text)


def sentence(text):
    """The eyebrow is a label with a middle dot between its parts. Under the title it
    reads as a sentence."""
    text = text.replace(" · ", ", ")
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def row(cells):
    return re.sub(r" {2,}", " ", "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")


def table(head, rows, line):
    for cells in rows:
        require(len(cells) == len(head),
                f"line {line}: a table row has {len(cells)} cells under {len(head)} headers: {cells[:1]}")
    return "\n".join([row(head), "|" + "---|" * len(head), *(row(cells) for cells in rows)])


def html_table(node):
    head, rows = None, []
    for part in children(node, "thead", "tbody"):
        for tr in children(part, "tr"):
            cells = [inline(cell) for cell in children(tr, "th", "td")]
            if part.tag == "thead":
                require(head is None, f"line {tr.line}: a pipe table has one header row")
                head = cells
            else:
                rows.append(cells)
    require(head, f"line {node.line}: a pipe table needs a header row")
    return table(head, rows, node.line)


def fenced(node):
    """A `<pre><code class="language-NAME">` block as a fenced code block. The text is
    taken as it is, so the block starts at the left margin of the source."""
    parts = [child for child in node.children if isinstance(child, Node) or child.strip()]
    if len(parts) != 1 or not isinstance(parts[0], Node) or parts[0].tag != "code":
        raise unknown(node, "a <pre> that is not one <code> element")
    code_node = parts[0]
    content = []
    for part in code_node.children:
        if isinstance(part, str):
            content.append(part)
        elif part.tag == "mark" and all(isinstance(child, str) for child in part.children):
            content.extend(part.children)
        else:
            raise unknown(part, "markup inside <pre><code>")
    text = "".join(content).strip("\n")
    language = next((c[len("language-"):] for c in sorted(code_node.classes) if c.startswith("language-")), "")
    fence = "```"
    while fence in text:
        fence += "`"
    return f"{fence}{language}\n{text}\n{fence}"


def answers(node):
    """The summary tiles: a label, a headline and a paragraph each."""
    rows = []
    for tile in children(node, "div"):
        parts = list(tile.elements())
        require([(part.tag, part.classes) for part in parts] == [("span", {"q"}), ("span", {"a"}), ("p", set())],
                f"line {tile.line}: a summary tile is span.q, span.a and a paragraph")
        rows.append([inline(part) for part in parts])
    return table(["Topic", "Summary", "Detail"], rows, node.line)


class Converter:
    def __init__(self, alt):
        self.alt = alt        # figure name to alternative text
        self.eyebrow = None   # held until the title it belongs under

    def picture(self, node):
        name = node.attrs["name"]
        return (
            f'<picture><source media="(prefers-color-scheme: dark)" srcset="figs/{name}-dark.svg">'
            f'<img src="figs/{name}.svg" alt="{html.escape(self.alt[name])}"></picture>'
        )

    def label(self, node):
        """The text of a part of a summary. The parts of a group are joined with commas,
        and a part that ends in a colon introduces the ones after it."""
        if isinstance(node, str):
            return " ".join(node.split())
        require(node.tag == "span", f"line {node.line}: a <summary> holds text and spans")
        out = ""
        for part in filter(None, (self.label(child) for child in node.children)):
            out += ("" if not out else " " if out.endswith(":") else ", ") + part
        return out

    def details(self, node):
        """A collapsible block. GitHub renders the Markdown between the tags when blank
        lines set it apart. The summary is inside an HTML line, so it becomes plain text."""
        parts = list(node.elements())
        require(parts and parts[0].tag == "summary", f"line {node.line}: <details> starts with a <summary>")
        summary = parts[0]
        labels = [text for text in (self.label(child) for child in summary.children) if text]
        require(labels, f"line {summary.line}: the <summary> is empty")
        text = html.escape(". ".join(labels), quote=False)
        body = Node("div", (), node.line)
        body.children = [child for child in node.children if child is not summary]
        return f"<details>\n<summary>{text}</summary>\n\n" + "\n\n".join(self.blocks(body)) + "\n\n</details>"

    def blocks(self, parent):
        out = []
        for node in parent.elements():
            tag, classes = node.tag, node.classes
            if tag == "div" and "eyebrow" in classes:
                self.eyebrow = sentence(inline(node))
            elif tag == "div" and "answers" in classes:
                out.append(answers(node))
            elif tag in WRAPPERS:
                out += self.blocks(node)
            elif tag in ("h1", "h2", "h3"):
                out.append("#" * int(tag[1]) + " " + inline(node))
                if tag == "h1" and self.eyebrow:
                    out.append(self.eyebrow)
                    self.eyebrow = None
            elif tag == "p" and "exchange" in classes:
                out.append(exchange(node))
            elif tag == "p" and "warning" in classes:
                out.append("> [!WARNING]\n> " + inline(node))
            elif tag == "p" and "src" in classes:
                continue  # points at notes that are not in the repository
            elif tag in ("p", "figcaption"):
                out.append(block_start(inline(node)))
            elif tag == "ul":
                out.append("\n".join("- " + block_start(inline(li)) for li in children(node, "li")))
            elif tag == "ol":
                out.append("\n".join(f"{n}. " + inline(li) for n, li in enumerate(children(node, "li"), 1)))
            elif tag == "pre":
                out.append(fenced(node))
            elif tag == "table":
                out.append(html_table(node))
            elif tag == "details":
                out.append(self.details(node))
            elif tag == FIGURE:
                out.append(self.picture(node))
            else:
                raise unknown(node)
        return out


def convert(body, alt, first_line=1):
    """`body` is the page from `<div class="page">` on, with figure placeholders. `alt`
    maps a figure name to its alternative text. `first_line` is where `body` starts in
    the source file, so that errors name the line to look at."""
    tree = Tree()
    tree.feed("\n" * (first_line - 1) + body)
    tree.close()
    require(tree.open == [tree.root], f"<{tree.open[-1].tag}> from line {tree.open[-1].line} is not closed")
    converter = Converter(alt)
    blocks = converter.blocks(tree.root)
    require(converter.eyebrow is None, "the eyebrow has no <h1> after it")
    return "\n\n".join(blocks) + "\n"
