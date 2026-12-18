"""Standalone HTML documents for `site/`.

A page source is a fragment that a host wraps. Here the build wraps it itself: a
document head, a reset that stands in for the host's, and a bar with the navigation in two rows,
the theme control and a switch to the Markdown of the page. CSS and JavaScript are inline.
"""
from pathlib import Path
import html
import re

import themes
from errors import require

STORAGE_KEY = "kserve-praxis-integration:theme"
INDEX = "index.html"

# What the host supplies around a fragment. It comes before the page styles, which override it.
RESET = """\
  body { margin: 0; font: 14px system-ui, sans-serif; }
  img { max-width: 100%; }
  [hidden] { display: none !important; }
"""

# Runs in the head, before the first paint, so a stored choice never flashes the other theme.
THEME_BOOT = f"""\
  (function () {{
    try {{
      var theme = localStorage.getItem("{STORAGE_KEY}");
      if (theme === "light" || theme === "dark") document.documentElement.setAttribute("data-theme", theme);
    }} catch (e) {{}}
  }})();
"""

# The control is hidden in the markup and shown from here, because it does nothing without JavaScript.
THEME_CONTROL = f"""\
  (function () {{
    var root = document.documentElement;
    var control = document.querySelector(".theme");
    var stored = root.getAttribute("data-theme");
    var current = stored === "light" || stored === "dark" ? stored : "system";
    control.querySelectorAll("input").forEach(function (input) {{
      input.checked = input.value === current;
      input.addEventListener("change", function () {{
        var choice = input.value;
        if (choice === "system") root.removeAttribute("data-theme");
        else root.setAttribute("data-theme", choice);
        try {{
          if (choice === "system") localStorage.removeItem("{STORAGE_KEY}");
          else localStorage.setItem("{STORAGE_KEY}", choice);
        }} catch (e) {{}}
      }});
    }});
    control.hidden = false;
  }})();
"""

# The Markdown view replaces the page in place. Its address ends in #markdown, so it can be linked.
VIEW_CONTROL = """\
  (function () {
    var control = document.querySelector(".view");
    if (!control) return;
    var page = document.querySelector(".page");
    var view = document.querySelector(".md-view");
    var source = view.querySelector(".md-source");
    var status = view.querySelector(".md-status");
    var draw = markdownFigures(page, view);
    function show(name, updateUrl = true) {
      var markdown = name === "markdown";
      page.hidden = markdown;
      view.hidden = !markdown;
      if (markdown && draw) draw();
      control.querySelectorAll("input").forEach(function (input) { input.checked = input.value === name; });
      if (!updateUrl) return;
      try { history.replaceState(null, "", markdown ? "#markdown" : location.pathname + location.search); } catch (e) {}
    }
    control.querySelectorAll("input").forEach(function (input) {
      input.addEventListener("change", function () { show(input.value); });
    });
    async function copy(embedded) {
      try {
        const value = embedded ? withEmbeddedFigures(source) : source.textContent;
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(value);
        } else {
          const text = document.createElement("textarea");
          text.value = value;
          document.body.append(text);
          text.select();
          try {
            if (!document.execCommand("copy")) throw new Error();
          } finally {
            text.remove();
          }
        }
        status.textContent = embedded ? "Copied with embedded PNGs" : "Copied";
      } catch {
        status.textContent = "Could not copy. Try again or select the source text.";
      }
    }
    view.querySelector(".md-copy").addEventListener("click", () => copy(false));
    view.querySelector(".md-embed")?.addEventListener("click", () => copy(true));
    control.hidden = false;
    function fromHash() {
      show(location.hash === "#markdown" ? "markdown" : "page", false);
    }
    addEventListener("hashchange", fromHash);
    fromHash();
  })();
"""

# The bar and the Markdown view line up with the reading column of `.page`.
CHROME = """\
  .site-bar {
    max-width: 1080px; margin: 0 auto; padding-top: 14px;
    padding-left: max(16px, env(safe-area-inset-left, 0px));
    padding-right: max(16px, env(safe-area-inset-right, 0px));
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px 24px;
    font-family: var(--sans); font-size: 13px; line-height: 1.4;
  }
  .site-bar nav { display: flex; flex-wrap: wrap; gap: 4px 20px; }
  .site-bar .groups { font-size: 14px; }
  .site-bar .groups a { font-weight: 600; }
  .site-bar .controls { order: 1; }
  .site-bar .group { order: 2; flex: 0 0 100%; padding-top: 8px; border-top: 1px solid var(--line); }
  .site-bar a { color: var(--muted); font-weight: 500; text-decoration: none; padding: 4px 0; border-bottom: 2px solid transparent; }
  .site-bar a:hover { color: var(--fg); }
  .site-bar a[aria-current] { color: var(--fg); border-bottom-color: var(--line-strong); }
  .controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; }
  .switch { display: inline-flex; gap: 2px; padding: 2px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); }
  .switch label { position: relative; display: block; }
  .switch input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
  .switch span { display: block; padding: 4px 10px; border-radius: 6px; color: var(--muted); font-weight: 500; }
  .switch input:checked + span { background: var(--code-bg); color: var(--fg); }
  .site-bar a:focus-visible, .switch input:focus-visible + span { outline: 2px solid var(--fg); outline-offset: 2px; border-radius: 4px; }
  @media (max-width: 480px) {
    .site-bar .groups { justify-content:space-between; width:100%; font-size:clamp(12px,3.4vw,14px); gap:4px 6px; }
    .site-bar .controls { justify-content:space-between; gap:6px; width:100%; }
    .site-bar .switch span { padding:5px clamp(5px,1.7vw,9px); }
    .site-bar .switch { font-size:12px; }
    .md-view .md-source { padding:12px; }
  }
  @media (max-width: 350px) {
    .site-bar { padding-inline:max(10px, env(safe-area-inset-left, 0px)) max(10px, env(safe-area-inset-right, 0px)); }
    .site-bar .groups { column-gap:4px; letter-spacing:-.01em; }
    .site-bar .group { font-size:12px; column-gap:12px; }
  }
  .md-view {
    max-width: 1080px; margin: 0 auto; padding-top: 28px; padding-bottom: 64px;
    padding-left: max(16px, env(safe-area-inset-left, 0px));
    padding-right: max(16px, env(safe-area-inset-right, 0px));
    font-family: var(--sans);
  }
  .md-images { display:flex; gap:6px; font-size:14px; align-items:center; cursor:pointer; }
  .md-images input { accent-color:var(--gw); }
  .md-figure, .md-view:has(.md-images input:not(:checked)) .md-embed { display:none; }
  .md-view:has(.md-images input:checked) .md-ref { display:none; }
  .md-view:has(.md-images input:checked) .md-figure { display:block; overflow-x:auto; background:var(--canvas); border:1px solid var(--line); border-radius:8px; }
  .md-figure img { display:block; width:100%; min-width:820px; }
  .md-tools { display: flex; flex-wrap:wrap; align-items: center; gap: 12px; margin-bottom: 12px; }
  .md-copy, .md-embed { font: inherit; font-size: 13px; font-weight: 500; padding: 6px 12px; border: 1px solid var(--line-strong); border-radius: 6px; background: var(--panel); color: var(--fg); cursor: pointer; }
  .md-copy:hover, .md-embed:hover { background: var(--code-bg); }
  .md-copy:focus-visible, .md-embed:focus-visible { outline: 2px solid var(--fg); outline-offset: 2px; }
  .md-status { font-size: 13px; color: var(--muted); }
  .md-source { margin: 0; padding: 16px 18px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); color: var(--fg); font-family: var(--mono); font-size: 13px; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; }
"""


CODE_MARKS = """
  pre mark {
    display: inline-block; vertical-align: top; min-width: 100%;
    background: color-mix(in srgb, var(--px) 18%, var(--panel));
    box-shadow: inset 3px 0 var(--px); border-radius: 4px;
    color: var(--fg); font-weight: 600;
  }
"""


def switch(name, label, choices):
    """A group of radio buttons drawn as one control. It is hidden in the markup and
    shown by its script."""
    items = "\n".join(
        f'      <label><input type="radio" name="{name}" value="{value}"><span>{text}</span></label>'
        for value, text in choices
    )
    return f'    <div class="switch {name}" role="radiogroup" aria-label="{label}" hidden>\n{items}\n    </div>\n'


def bar(nav, current, markdown, group=None):
    """`nav` are (group label, links) pairs, and the links are (file name, label) pairs.
    The first row lists the groups, each linked to its first page. The second row lists
    the pages of one group: the group that has `current`, the file name of the document
    the bar is rendered into, or else the group named by `group`. The index has no second
    row. `markdown` says whether the document has a Markdown view."""
    def link(href, label, mark):
        return f'    <a href="{href}"{mark}>{html.escape(label)}</a>'

    here = ' aria-current="page"'
    active = next((label for label, links in nav if current in dict(links)), group)
    groups = [link(INDEX, "Overview", here if current == INDEX else "")]
    groups += [link(links[0][0], label, ' aria-current="true"' if label == active else "") for label, links in nav]
    pages = ""
    for label, links in nav:
        if label == active:
            items = "\n".join(link(href, name, here if href == current else "") for href, name in links)
            pages = f'  <nav class="group" aria-label="{html.escape(label)}">\n{items}\n  </nav>\n'
    view = switch("view", "View", (("page", "Page"), ("markdown", "Markdown"))) if markdown else ""
    theme = switch("theme", "Theme", (("system", "System"), ("light", "Light"), ("dark", "Dark")))
    return (
        '<div class="site-bar">\n'
        '  <nav class="groups" aria-label="Sections">\n' + "\n".join(groups) + "\n  </nav>\n"
        f"{pages}"
        f'  <div class="controls">\n{view}{theme}  </div>\n'
        "</div>\n"
    )


def markdown_view(markdown, body):
    images = re.compile(r"^!\[.*\]\(https://[^)]+/figs/png/([a-z0-9-]+)\.png\)$", re.M)
    names = images.findall(markdown)
    require(names == re.findall(r'<svg data-figure="([^"]+)"', body),
            "Markdown images do not match the page figures")
    source = images.sub(r'<span class="md-ref" data-image="\1">\g<0></span>', html.escape(markdown, quote=False))
    # Mirror whole highlighted lines without changing the copyable Markdown.
    for block in re.findall(r"<mark>([^<]+)</mark>", body):
        lines = html.escape(html.unescape(block), quote=False)
        source = source.replace(f"\n{lines}\n", f"\n<mark>{lines}</mark>\n")
    toggle = (
        '<button type="button" class="md-embed">Copy with images</button>'
        '<label class="md-images"><input type="checkbox" checked>Show figures</label>'
    ) if names else ""
    return (
        '<div class="md-view" hidden>\n'
        '  <div class="md-tools"><button type="button" class="md-copy">Copy Markdown</button>'
        f'{toggle}<span class="md-status" role="status"></span></div>\n'
        f'  <pre class="md-source" tabindex="0">{source}</pre>\n'
        "</div>\n\n"
    )


def document(title, description, font_links, css, body, nav, current, markdown=None, group=None):
    """A complete document. `css` is the stylesheet and `body` is everything from
    `<div class="page">` on. `markdown` is the same page as Markdown, for the view that
    shows it as text to copy. `nav`, `current` and `group` are passed to `bar`."""
    source = Path(__file__).resolve().parents[1] / "src"
    def asset(name):
        return (source / name).read_text(encoding="utf-8")

    if current == INDEX:
        behavior = asset("playback.js") + asset("compare.js")
    else:
        behavior = asset("reading.js")
        if 'class="binding"' in body:
            behavior = behavior.replace("/* YAML connections */", asset("bindings.js"))
    diagrams = themes.marks_css(css)
    css = css.removesuffix(diagrams)
    if current == INDEX:
        css += asset("playback.css")
    if "<mark>" in body:
        css += CODE_MARKS
    view_script = asset("markdown.js") + VIEW_CONTROL if markdown else ""
    fonts = "".join(link + "\n" for link in font_links)
    plain = html.escape(description.replace("`", ""))
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n"
        f'<meta name="description" content="{plain}">\n'
        f"<script>\n{THEME_BOOT}</script>\n"
        f"{fonts}"
        f"<style>\n{RESET}</style>\n"
        f"<style>\n{css}</style>\n"
        f'<style id="diagram-styles">\n{diagrams}</style>\n'
        f"<style>\n{CHROME}</style>\n"
        "</head>\n"
        "<body>\n"
        f"{bar(nav, current, markdown is not None, group)}\n"
        f"{body.rstrip()}\n\n"
        f"{markdown_view(markdown, body) if markdown is not None else ''}"
        f"<script>\n{THEME_CONTROL}\n{view_script}\n{behavior}</script>\n"
        "</body>\n"
        "</html>\n"
    )


def index_body(sections):
    """The overview and a collapsible directory with the same groups as the navigation."""
    groups = []
    for label, entries in sections:
        links = "\n".join(
            f'<li><a href="{href}">{html.escape(name)}</a></li>' for href, name in entries
        )
        groups.append(f'<div><h3>{html.escape(label)}</h3><ul>{links}</ul></div>')
    directory = '<div class="directory">' + "\n".join(groups) + '</div>'
    overview = Path(__file__).resolve().parents[1] / "src" / "index.html"
    return overview.read_text(encoding="utf-8").replace("<!-- topics -->", directory)


def redirect(href, title):
    """The document left at the address of a page that was renamed."""
    name = html.escape(title)
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{name}</title>\n"
        f'<meta http-equiv="refresh" content="0; url={href}">\n'
        f'<link rel="canonical" href="{href}">\n'
        "</head>\n"
        "<body>\n"
        f'<p>The content is now in <a href="{href}">{name}</a>.</p>\n'
        "</body>\n"
        "</html>\n"
    )
