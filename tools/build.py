#!/usr/bin/env python3
"""Build everything that is generated from `src/` and `tools/`.

Usage: build.py [--out DIR]

Writes, under DIR (the repository root by default):
  docs/NAME.md               the page as GitHub-flavoured Markdown
  docs/figs/FIG[-dark].svg   every figure as a standalone file, light and dark
  docs/doc-edition.md        the decision as one document, composed from the pages
  site/NAME.html, index.html standalone HTML documents, each with a Markdown view
  build/artifact/NAME.html   the page with the stylesheet and its figures inlined, for the host

`docs/figs/png/` is not written here. `tools/png.py` renders it, and the build leaves it alone.

A page that was renamed keeps its old address: `site/OLD.html` forwards to the new page
and `docs/OLD.md` points at it.

Files in those directories that the build no longer produces are removed. The output
depends on `src/` and `tools/` only, so two runs give the same bytes.
"""
import argparse
import html
import re
import sys
from pathlib import Path
from typing import NamedTuple

import edition
import html2md
import site_html
import themes
from errors import BuildError, require
from layout import FlowFig
from figures import FIGURES
import migration_figures  # register the migration diagrams
import ownership_figures  # register the control plane diagrams

ROOT = Path(__file__).resolve().parent.parent
GENERATED = ("docs", "site", "build/artifact")
KEPT = "docs/figs/png/"  # rendered by tools/png.py
STYLE = "src/style.css"

SITE_TITLE = "KServe, MaaS and Praxis integration"
SITE_LEDE = "Standalone Praxis would simplify how MaaS implements and operates model routing and policy enforcement."


class Group(NamedTuple):
    label: str           # in the navigation and on the site index
    artifact_title: str  # a fragment can be listed by itself


DECISION = Group("Integration", "Praxis {}")
MIGRATION = Group("Migration", "Praxis {}")
ANALYSIS = Group("Analysis", "MaaS and KServe {}")
TESTING = Group("Testing", "Praxis {}")


class Page(NamedTuple):
    name: str         # src/NAME.html
    description: str  # page metadata
    group: Group


# In the order of the navigation. The pages of a group follow each other.
PAGES = (
    Page("decision", "The approved publication API, backend discovery and controller responsibilities.", DECISION),
    Page("alternatives", "Other integration options and the resources each controller would own.", DECISION),
    Page("migration-adr", "Cluster preflight, automatic upgrade to 3.7 and recovery on Praxis.", MIGRATION),
    Page("walkthrough", "Follow a tenant through preparation, route delegation and cleanup. Explore the YAML references.", MIGRATION),
    Page("api", "Existing Gateway claims, proposed delegation and readiness evidence.", MIGRATION),
    Page("flows", "Model and API requests, controller reconciliation, watches and recovery.", MIGRATION),
    Page("migration", "Preflight, listener drain, quota transfer and recovery for operators.", MIGRATION),
    Page("external-models", "Provider routing, credentials, admission and checks for mixed tenants.", MIGRATION),
    Page("external-models-plan", "Work per owner, egress analysis and unverified points for external models.", MIGRATION),
    Page("context", "Why standalone Praxis, how the request path changes and what the Gateway API Inference Extension still provides.", ANALYSIS),
    Page("policy-parity", "What PPE supports, what Praxis still needs and how MaaS verifies access and token balances.", ANALYSIS),
    Page("modes", "How Gateway API, Envoy external processing and standalone Praxis route requests.", ANALYSIS),
    Page("components", "Controllers and servers, their installation and failure behaviour.", ANALYSIS),
    Page("resources", "Which controllers read, write and watch each resource.", ANALYSIS),
    Page("features", "Settings and limitations across KServe, MaaS and AGC.", ANALYSIS),
    Page("code-map", "Repository entry points and call sequences at the revisions reviewed.", ANALYSIS),
    Page("assessment", "Shared ownership, implicit dependencies and possible improvements.", ANALYSIS),
    Page("control-planes", "Which operator and controller owns each object and status, what reacts to what, and what 3.7 changes.", ANALYSIS),
    Page("acceptance", "Preflight blockers, version compatibility, upgrade and recovery on Praxis.", TESTING),
    Page("cutover", "Measured stream completion, policy reloads, counter changes and test limitations.", TESTING),
    Page("testing", "Historical audit of MaaS test scenarios and gaps in the end-to-end suites.", TESTING),
)

# Old page name to the page that replaced it.
REDIRECTS = {"ingress-paths": "decision", "cr-relationships": "alternatives"}

# A link from one page to another is relative in the sources, which is what site/ needs.
# The Markdown gets the .md name. The fragments under build/artifact/ are hosted one per
# address, so there the link points at the published site.
SITE_URL = "https://bartoszmajsak.github.io/kserve-praxis-integration/"
RAW_URL = "https://raw.githubusercontent.com/bartoszmajsak/kserve-praxis-integration/main/docs/"
PAGE_LINK = re.compile(r'href="([a-z0-9-]+)\.html(#[^"]*)?"')

PLACEHOLDER = re.compile(r"^([ \t]*)<!-- figure: ([a-z0-9-]+) -->[ \t]*$", flags=re.M)
BODY = '<div class="page">'


class Source(NamedTuple):
    head: str         # the title, the meta and the font link
    title: str        # as text, entities decoded
    font_links: list
    body: str         # from the page div on, placeholders included
    body_line: int    # line of the page div in the file


def read_source(page):
    """Split a page source into its parts and check that it is still a fragment: a title
    and a font link in front of the page div, no style block (the pages share
    `src/style.css`) and no document skeleton."""
    text = (ROOT / "src" / f"{page.name}.html").read_text(encoding="utf-8")
    require(text.startswith("<title>"), f"{page.name}: the source has to start with <title>")
    require(BODY in text, f"{page.name}: no {BODY}")
    skeleton = re.search(r"<(!doctype|html|head|body)\b", text, flags=re.I)
    if skeleton:
        raise BuildError(f"{page.name}: the source is a fragment, {skeleton.group(0)} does not belong in it")
    head, body = text.split(BODY, 1)
    require("<style" not in text, f"{page.name}: the pages share {STYLE}, a source has no <style> block")
    title = re.match(r"<title>(.*?)</title>", head)
    require(title, f"{page.name}: the <title> is not closed on the first line")
    links = re.findall(r"<link [^>]*>", head)
    return Source(head, html.unescape(title.group(1)), links, BODY + body, head.count("\n") + 1)


def check_classes(page, figs, css):
    """Every class a figure uses needs a rule among the diagram rules of the stylesheet."""
    svg = "\n".join(fig.inline() for fig in figs.values())
    used = {c for classes in re.findall(r'class="([^"]+)"', svg) for c in classes.split()}
    defined = set(re.findall(r"\.([a-z][a-z0-9-]*)", themes.marks_css(css)))
    missing = sorted(used - defined)
    require(not missing, f"{page.name}: figure classes without a rule in {STYLE}: {missing}")


def inline_figures(body, figures):
    def render(match):
        indent, name = match.groups()
        # Only the first SVG represents the Markdown figure. A compact
        # alternative for narrow screens may follow in the same placeholder.
        return figures[name].inline(indent).replace("<svg ", f'<svg data-figure="{name}" ', 1)
    return PLACEHOLDER.sub(render, body)


def portable(markdown):
    """The Markdown of a page for pasting somewhere else: figures as plain PNG images,
    which more places take than SVG, and links to other pages with their full address."""
    markdown = re.sub(
        r'<picture><source [^>]*><img src="figs/([^"]+)\.svg" alt="([^"]*)"></picture>',
        lambda m: f"![{html.unescape(m.group(2))}]({RAW_URL}figs/png/{m.group(1)}.png)",
        markdown,
    )
    return re.sub(r"\]\(([a-z0-9-]+)\.md(#[^)]*)?\)", lambda m: f"]({SITE_URL}{m.group(1)}.html{m.group(2) or ''})", markdown)


def check_markdown_links(files):
    """Check relative links after conversion, including the two composed editions."""
    pages = {Path(path).name: text for path, text in files.items() if path.endswith(".md")}
    anchors = {}
    for name, text in pages.items():
        anchors[name] = set()
        for heading in re.findall(r"^#{1,6} +(.+)", text, flags=re.M):
            title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", heading)
            slug = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
            anchors[name].add(slug)

    for name, text in pages.items():
        for label, fragment in re.findall(r"\]\(([a-z0-9-]+\.md)?(#[^)]*)?\)", text):
            target = label or name
            require(target in pages, f"{name}: no page {target}")
            if fragment:
                require(fragment[1:] in anchors[target], f"{name}: no heading {target}{fragment}")


def render():
    """Every generated file as {path relative to the output root: content}."""
    out, placed = {}, {}
    css = (ROOT / STYLE).read_text(encoding="utf-8")
    themes.check_tokens(css)
    base_css = css
    css = (css[:css.index(themes.MARKS)] + (ROOT / "src/migration.css").read_text(encoding="utf-8")
           + themes.marks_css(base_css) + (ROOT / "src/flow-marks.css").read_text(encoding="utf-8"))
    standalone = {theme: themes.standalone_css(css, theme) for theme in themes.THEMES}
    original = {theme: themes.standalone_css(base_css, theme) for theme in themes.THEMES}
    sources = {page.name: read_source(page) for page in PAGES}
    groups = list(dict.fromkeys(page.group for page in PAGES))
    require(
        [page.group for page in PAGES] == [group for group in groups for page in PAGES if page.group == group],
        "PAGES: the pages of a group have to follow each other",
    )
    nav = [
        (group.label, [(f"{p.name}.html", sources[p.name].title) for p in PAGES if p.group == group])
        for group in groups
    ]

    def build_figures(page_name, body, *, skip=()):
        figs = {}
        for _, name in PLACEHOLDER.findall(body):
            if name in skip:
                continue
            require(name in FIGURES, f"{page_name}: no figure named {name} in tools/figures.py")
            require(name not in placed, f"figure {name} is placed twice, the second time in {page_name}")
            placed[name] = page_name
            figs[name] = FIGURES[name].build()
        prefixes = [fig.p for fig in figs.values()]
        require(len(set(prefixes)) == len(prefixes), f"{page_name}: two figures share an id prefix: {prefixes}")
        for name, fig in figs.items():
            for theme in themes.THEMES:
                suffix = "" if theme == "light" else f"-{theme}"
                colors = standalone if isinstance(fig, FlowFig) else original
                out[f"docs/figs/{name}{suffix}.svg"] = fig.standalone(colors[theme], themes.BACKGROUND[theme])
        return figs

    for page in PAGES:
        src = sources[page.name]

        figs = build_figures(page.name, src.body)
        check_classes(page, figs, css)

        body = inline_figures(src.body, figs)
        require("<!-- figure:" not in body, f"{page.name}: a figure placeholder has to be on a line of its own")
        for target, _ in PAGE_LINK.findall(src.body):
            require(target in sources or target in {"migration-edition", edition.NAME, "index"}, f"{page.name}: link to {target}.html, which is not a page")

        alt = {name: FIGURES[name].alt for name in figs}
        try:
            markdown = html2md.convert(src.body, alt, src.body_line)
        except BuildError as error:
            raise BuildError(f"{page.name}: {error}") from None

        out[f"docs/{page.name}.md"] = markdown
        title = html.escape(page.group.artifact_title.format(src.title.lower()))
        head = re.sub(r"<title>.*?</title>", lambda m: f"<title>{title}</title>", src.head, count=1)
        out[f"build/artifact/{page.name}.html"] = (
            f"{head.rstrip()}\n<style>\n{css}</style>\n\n"
            + PAGE_LINK.sub(lambda m: f'href="{SITE_URL}{m.group(1)}.html{m.group(2) or ""}"', body)
        )
        out[f"site/{page.name}.html"] = site_html.document(
            f"{src.title} - {SITE_TITLE}", page.description, src.font_links, css, body, nav, f"{page.name}.html",
            markdown=portable(markdown),
        )

    # Keep the full directory available without repeating the section descriptions.
    fonts = sources[PAGES[0].name].font_links
    listed = {group: links.copy() for group, (_, links) in zip(groups, nav)}
    listed[DECISION].append((f"{edition.NAME}.html", "Integration doc edition"))
    listed[MIGRATION].append(("migration-edition.html", "Migration doc edition"))
    overview = site_html.index_body([(group.label, entries) for group, entries in listed.items()])
    chart = migration_figures.RequestComparison()
    figures = build_figures("index", overview, skip=("overview",))
    charts = {"overview": chart, **figures}
    unplaced = sorted(set(FIGURES) - set(placed))
    require(not unplaced, f"figures without a placeholder in any page: {unplaced}")
    overview_css = css + (ROOT / "src/overview.css").read_text(encoding="utf-8")
    check_classes(Page("index", SITE_LEDE, DECISION), charts, overview_css)
    for theme in themes.THEMES:
        suffix = "" if theme == "light" else f"-{theme}"
        out[f"docs/figs/overview{suffix}.svg"] = chart.standalone(
            themes.standalone_css(overview_css, theme), themes.BACKGROUND[theme],
        )
    intro = html2md.convert(overview, {"overview": chart.label, **{name: FIGURES[name].alt for name in figures}})
    out["docs/index.md"] = intro
    out["site/index.html"] = site_html.document(
        SITE_TITLE, SITE_LEDE, fonts, overview_css,
        inline_figures(overview, charts), nav, site_html.INDEX,
        markdown=portable(intro),
    )

    for old, new in REDIRECTS.items():
        require(new in sources and old not in sources, f"redirect {old}: the target has to be a page and the old name not")
        title = sources[new].title
        out[f"site/{old}.html"] = site_html.redirect(f"{new}.html", title)
        out[f"docs/{old}.md"] = f"# Moved\n\nThe content is now in [{title}]({new}.md).\n"

    # The doc edition is composed from the pages, so their figures appear in it a second time.
    # It is listed on the index and not in the navigation, which shows the pages of its group.
    def add_edition(name, title, description, source, group):
        figs = {key: FIGURES[key].build() for _, key in PLACEHOLDER.findall(source)}
        try:
            markdown = html2md.convert(source, {key: FIGURES[key].alt for key in figs})
        except BuildError as error:
            raise BuildError(f"{name}: {error}") from None
        out[f"docs/{name}.md"] = markdown
        out[f"site/{name}.html"] = site_html.document(
            f"{title} - {SITE_TITLE}", description, fonts, css,
            inline_figures(source, figs),
            nav, f"{name}.html", markdown=portable(markdown), group=group.label,
        )

    add_edition(edition.NAME, edition.TITLE, edition.DESCRIPTION,
                edition.compose({name: src.body for name, src in sources.items()}), DECISION)
    migration = re.sub(r'<section class="record">.*?</section>', '', sources['migration-adr'].body, flags=re.S)
    add_edition("migration-edition", "Tenant migration ADR", "The proposed migration decision without YAML examples.",
                migration, MIGRATION)
    check_markdown_links(out)
    return out


def write(root, files):
    for directory in GENERATED:
        for path in sorted((root / directory).rglob("*")):
            name = path.relative_to(root).as_posix()
            if path.is_file() and name not in files and not name.startswith(KEPT):
                path.unlink()
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)


def main():
    parser = argparse.ArgumentParser(description="Build docs/, site/ and build/artifact/ from src/ and tools/.")
    parser.add_argument("--out", type=Path, default=ROOT, help="output root (default: the repository root)")
    root = parser.parse_args().out
    try:
        files = render()
    except BuildError as error:
        sys.exit(f"build: {error}")
    write(root, files)
    print(f"wrote {len(files)} files under {root}")


if __name__ == "__main__":
    main()
