# KServe, MaaS and Praxis

[Start with the overview](docs/index.md) or open `site/index.html` in a browser to compare request routing, policy enforcement and endpoint selection.

## Architecture decisions

- **Approved integration.** The [KServe integration ADR](docs/decision.md) keeps `MaaSModelRef` as the publication API. KServe reports the backend, MaaS defines policy and the AI Gateway Controller (AGC) configures routing. See the [alternatives](docs/alternatives.md).
- **Proposed migration.** The [migration ADR](docs/migration-adr.md) proposes a cluster-wide preflight for MaaS and AI Gateway. If all tenants qualify, they move to Praxis automatically. The [walkthrough](docs/walkthrough.md) connects the tenant Gateway claim to model publications and routes.

Both decisions have short editions for design reviews, one for [integration](docs/doc-edition.md) and one for [migration](docs/migration-edition.md).

## Migration details

- [API and status](docs/api.md) and [controller responsibilities](docs/flows.md) explain what each controller writes, observes and verifies.
- [Upgrade and recovery](docs/migration.md) covers stream completion, token accounting and route retirement. [External models](docs/external-models.md) covers the additional checks for providers in a mixed tenant.

## Analysis

[MaaS policy parity](docs/policy-parity.md) shows how the tenant proxy enforces access and quota. It separates upstream PPE support from the checks required on the release image, including reuse of Limitador counters.

[Why standalone Praxis](docs/context.md#why-standalone-praxis) compares the payload processing calls that would go away with the extra forwarding hop through Praxis. Compare [data plane modes](docs/modes.md), then use the [component map](docs/components.md), [resources](docs/resources.md), [features](docs/features.md) and [code map](docs/code-map.md) to trace the dependencies in the [architecture assessment](docs/assessment.md).

## Testing

- [Acceptance tests](docs/acceptance.md) cover the 3.6 hold, independent KServe upgrades and forward recovery on Praxis.
- [Spike results](docs/cutover.md) document what the experiments on kind demonstrated and what remains open.
- [Coverage audit](docs/testing.md) estimates which scenarios the MaaS test suites covered at the revisions reviewed.

## Reading

The pages are published at https://bartoszmajsak.github.io/kserve-praxis-integration/ with a light and dark theme switch. Every page has a Markdown view at `#markdown`. Figures render from the page itself, including offline. Clear **Show figures** to inspect the image links.

**Copy Markdown** keeps the published image URLs. Before publication, **Copy with images** embeds PNGs in the Markdown for editors that support data URLs. The files under `docs/` use relative links to the local figures.

The overview numbers the same five steps on both paths. Use **Play flow** to follow the request and response, or select a number to inspect a step. The timing illustrates the order of calls. It gives no estimate of latency. Select a component or topic to compare both paths. The walkthrough connects the corresponding YAML references. GitHub renders static versions of the diagrams and examples in [`docs/`](docs/), and the figures follow its light or dark theme.

[`site/`](site/) is the source of the published pages: standalone HTML that also works from the file system, so you can clone the repository and open `site/index.html` in a browser.

## Local review

Run `make review` with Python 3.10+ and [Hunk 0.26+](https://github.com/modem-dev/hunk/releases/tag/v0.26.0) on Linux or macOS. If your shell selects an older version, use `HUNK=/path/to/hunk make review`. Open [the review overlay](http://127.0.0.1:18765/). The server renders the site in memory, reloads on source changes and keeps the last successful build visible if the next one fails. Stop the server with Ctrl+C.

The browser saves one comment draft per page and one reply draft per thread for this checkout and port. A rebuild restores your draft and cursor after you pause typing. If the passage changed, appears more than once or the diagram changed, choose **Reattach** to select a new location. Use **Resume reply** to continue a draft in another thread.

Drafts stay in your browser until you save or discard them. Clearing site data removes them. If two tabs edit the same draft or browser storage is unavailable, the editor shows which drafts need the tab to stay open.

- Select text in **Page** view and choose **Comment**, or choose **Pin diagram** and click the figure. Write feedback in your own words. **Save comment** and **Save reply** keep it local.
- Open **Comments** to jump to a quote, reply, resolve or reopen. Each thread records the source file and line. Diagram pins include the embedding page and renderer, with coordinates for labels that have no unique source line.
- **Clear all comments** asks for confirmation before permanently deleting open and resolved threads and their replies across all pages. It also discards reply drafts in this browser. Work already sent to an agent continues.
- To involve an agent, start the server in Herdr. Use **Connect Herdr** to select a name or pane ID from `herdr agent list` in that session. Choose **Send to agent**, review the message and recipient, then select **Send**.
- The agent uses the latest reviewer message in each thread. It answers questions, makes clearly requested local documentation edits and asks for clarification when the wording is ambiguous or requests conflict. A follow-up can ask about an edit or request a new one in the same thread.
- If the quote changes, the thread remains available for replies. To request an edit, choose **Reattach** and select the new text or pin the diagram. Reattaching keeps the previous quote and sends nothing.
- If the agent is busy, the server queues your send and delivers it when that pane is ready. Open **Comments → Send queue** to inspect or cancel a waiting send. Cancelling a batch keeps all its comments.

To send several comments together, check individual threads or use **Select all** across pages. Choose **Send selected**, review the list and confirm. Selections follow you between pages in the same tab. Questions and edits travel together in one Herdr prompt. The agent replies in each thread and builds and checks any changes together.

Use **Overall instructions** in the send preview to guide the response to one comment or a whole batch. For example, “Discuss the trade-offs first. Leave the files unchanged.” The instructions apply only to that send and stay out of the saved comments.

The local server delivers sends in order for each pane, even if you close the browser. Pending sends and their instructions stay in `.review/queue.json` through rebuilds and restarts. Delivery resumes when the server is running and Hunk is connected.

If a selected comment, its quote or the recipient changes, the server pauses the whole send. Remove the paused entry, review the comments and send again. If delivery is unconfirmed, check the original pane first. The server never retries an uncertain delivery. Clearing all comments also clears the queue.

Only unsent reviewer messages in open threads are eligible. A new reply can go to the agent even if it already answered an earlier message. Reopening a thread never repeats a previous send.

**Copy review link** in the Herdr panel includes the selected pane, session and current thread. Opening it connects that browser tab to the same agent. The recipient stays selected as you navigate. A different session or a replaced terminal requires a new selection. Opening a link sends no feedback.

The server runs `hunk patch --web --no-open` with a snapshot of the sources, including unchanged lines. The terminal prints the command to inspect the current session. Hunk replies appear in the overlay. A rebuild creates a new session and restores open threads with matching sources. Changed or ambiguous anchors remain in the sidebar for review.

Threads stay in `.review/threads.json` on this machine. Use `python3 tools/review.py --open-comments` to list open threads, `python3 tools/review.py --thread ID` to read one conversation and `python3 tools/review.py --reply ID` to post a reply from stdin while the server runs. The overlay and review data are excluded from GitHub Pages.

Run `make review-test` for the offline server checks. With `playwright-core` and Chromium installed, `node --test tools/test_review_browser.cjs` also exercises live reload without contacting Hunk or Herdr.

## Building

You need Python 3 and `make`. The build uses the standard library only and no network.

`make build` regenerates everything under `docs/` and `site/` from `src/` and `tools/`. Both directories are committed, so edit `src/` or `tools/`, run `make build` and commit the result with your change.

`make png` renders the light figures to `docs/figs/png/`, for places that do not take SVG. It needs `rsvg-convert`, so run it after a figure changed and commit the result.

`make check` builds into a temporary directory and fails if the committed `docs/` or `site/` differ from it, or if a PNG was rendered from an older version of its figure. CI runs it on every push and pull request.

`make build` also writes `build/artifact/<page>.html`, which is not committed. It is the page source with the stylesheet and the figures inlined, in the fragment format of the hosting tool that the pages are published to as well.

`.github/workflows/pages.yml` deploys `site/` to GitHub Pages on every push to `main`, after the same `make check`. It can also be started by hand.

## Layout

```
src/                  page sources: an HTML fragment each, with a placeholder per figure
src/style.css         the stylesheet all pages share, with the colour tokens and the diagram rules
tools/build.py        what `make build` runs, with the list of pages
src/migration.css     layouts and controls for the overview and migration
src/flow-marks.css    diagram rules for the migration figures
src/compare.js        connects the overview to the detailed comparisons
src/playback.js       plays or steps through the request and response
src/playback.css      playback controls and active steps
src/overview.css      styles the request comparison
src/markdown.js       previews diagrams and embeds them in copied Markdown
src/reading.js        navigation, code examples and migration steps
src/bindings.js       links between YAML fields in the walkthrough
tools/figures.py      integration and component diagrams
tools/layout.py       layout helpers for request flows
tools/migration_figures.py  migration diagrams
tools/figkit.py       drawing primitives for the figures
tools/themes.py       light and dark colours of the standalone figures
tools/html2md.py      HTML to Markdown converter
tools/edition.py      composes the integration ADR from sections of the pages
tools/png.py          renders the PNG figures and checks that they are current
tools/site_html.py    standalone HTML documents, navigation, theme switch and Markdown view
tools/errors.py       the error a failed build check raises
docs/                 generated Markdown, with the figures as SVG in docs/figs/
site/                 generated standalone HTML
build/artifact/       generated fragments for the hosting tool, ignored by git
.github/workflows/    build.yml runs `make check`, pages.yml deploys site/ on push to main
```

## Adding a figure

1. Write a function in `tools/figures.py` that returns the figure, and register it under a name with a short alternative text:

   ```python
   @figure("relationships-option-3", "Custom resources in option 3")
   def relationships_option_3():
       f = RelFig("r4", 1040, 540, "Long description for screen readers.")
       ...
       return f
   ```

   The first argument of `RelFig` and `Fig` prefixes the SVG ids. It has to differ from the other figures on the same page.

2. Put the placeholder on a line of its own in the page source, inside the same markup the other figures use:

   ```html
   <figure>
     <div class="scroll">
       <!-- figure: relationships-option-3 -->
     </div>
     <figcaption>...</figcaption>
   </figure>
   ```

3. Run `make build`. It inlines the figure in the HTML, writes `docs/figs/relationships-option-3.svg` and `docs/figs/relationships-option-3-dark.svg`, and references both from the Markdown.

A new mark or accent needs a rule in `src/style.css`, after the `/* diagram marks` comment. The standalone SVGs are built from those rules, with the colour of each token taken from the table in `tools/themes.py`. The build stops when a figure uses a class that has no rule, or when the table and the tokens of the stylesheet disagree.

A new page is a file in `src/` and an entry in `PAGES` in `tools/build.py`. A page that is renamed gets an entry in `REDIRECTS`, so that its old address forwards to the new one.
