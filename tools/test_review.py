"""Offline checks for the local review bridge. No running agent or daemon required."""
import io
import json
import re
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import review


class ReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        store = patch.object(review, "STORE", Path(temp.name) / "threads.json")
        store.start()
        self.addCleanup(store.stop)
        self.source = '<div class="page">\n<p>Select <strong>this</strong></p>\n</div>'
        self.files = {"example.html": self.source}
        self.data = dict(action="comment", page="example.html", line=2,
                         heading="Sample", quote="Select this", start=0, text="Where is this?")
        self.review = review.Review(self.files, "sample-session", {})

    def test_overlay_maps_repeated_lines_without_modifying_the_build(self):
        source = self.source.replace("</div>", "<p>Select <strong>this</strong></p>\n</div>")
        page = '<head></head><body>' + source + '<div class="md-view" hidden></div></body>'
        result = review.annotate(page, source)
        self.assertIn('<p data-rv="2">', result)
        self.assertIn('<p data-rv="3">', result)
        self.assertNotIn('data-rv', page)
        self.assertIn('+++ b/src/example.html', ''.join(review.snapshot(self.files)))

    def test_draft_signatures_follow_source_and_diagram_changes(self):
        source = self.source.replace("</div>", "<!-- figure: drain -->\n</div>")

        def hashes(body, label="A"):
            figure = '<svg data-figure="drain">\n</svg>\n<svg>' + label + '</svg>'
            page = body.replace("<!-- figure: drain -->", figure)
            result = review.annotate('<head></head><body>' + page + '<div class="md-view"></div></body>', body)
            self.assertIn('data-revision="__REVIEW_REVISION__"', result)
            self.assertIn('data-project="' + review.digest(str(review.ROOT))[:16] + '"', result)
            return re.search(r'data-lines="([^"]+)"', result)[1].split(",")

        original = hashes(source)
        self.assertEqual(original, hashes("\n" + source)[1:])
        self.assertNotEqual(original[1], hashes(source.replace("Select", "Edit"))[1])
        self.assertNotEqual(original[2], hashes(source, "B")[2])
        self.assertEqual(original[2], hashes(source.replace("Select", "Edit"))[2])

    def test_moved_and_changed_anchors(self):
        self.review.update(self.data)
        moved = {"example.html": "\n" + self.source}
        restored = review.Review(moved, "next-session", {})
        self.assertEqual(restored.threads[0]["line"], 3)
        self.assertEqual(restored.threads[0]["anchor"], 3)
        changed = {"example.html": self.source.replace("Select", "New")}
        stale = review.Review(changed, "last-session", {})
        self.assertTrue(stale.threads[0]["stale"])
        with patch.object(review, "command") as command:
            stale.sync()
            command.assert_not_called()

    @patch.object(review, "command")
    def test_clear_all_removes_only_mirrored_notes_and_persists_across_rebuilds(self, command):
        files = {**self.files, "other.html": self.source}
        current = review.Review(files, "session", {})
        tid = current.update(self.data)
        current.update(dict(action="reply", id=tid, text="Answer", agent=True))
        resolved = current.update(dict(self.data, page="other.html"))
        current.update(dict(action="resolve", id=resolved))
        current.update(self.data)
        current.threads[-1]["stale"] = True
        current.save()
        current.sent[tid] = ["root", "reply"]
        command.return_value = {"comments": [{"noteId": "unrelated", "body": "Independent"},
                                            {"noteId": "root"}, {"noteId": "reply", "parentId": "root"}]}
        before = current.state()
        cleared = current.state(dict(action="clear", revision=before["revision"]))
        removed = [c.args for c in command.call_args_list if c.args[1] == "rm"]
        self.assertEqual(removed, [("comment", "rm", "session", "reply"),
                                   ("comment", "rm", "session", "root")])
        self.assertEqual(cleared["threads"], [])
        self.assertEqual(current.sent, {})
        self.assertEqual(review.read_threads(), [])
        self.assertEqual(review.Review(files, "new-session", {}).threads, [])
        with self.assertRaises(ValueError):
            current.update(dict(action="reply", id=tid, agent=True, text="Late reply"))
        new_id = current.update(self.data)
        self.assertEqual([t["id"] for t in review.read_threads()], [new_id])

    @patch.object(review, "command")
    def test_clear_requires_confirmation_of_the_latest_threads(self, command):
        self.batch("Question")
        command.return_value = {"comments": []}
        revision = self.review.state()["revision"]
        self.batch("New thread")
        for expected in (None, "", revision):
            with self.assertRaisesRegex(ValueError, "changed"):
                self.review.state(dict(action="clear", revision=expected))
        self.assertEqual(len(review.read_threads()), 2)
        self.assertFalse(any(c.args[1] == "rm" for c in command.call_args_list))

    @patch.object(review, "command")
    def test_clear_resyncs_hunk_before_accepting_confirmation(self, command):
        self.batch("Question")
        command.return_value = {"comments": []}
        revision = self.review.state()["revision"]
        command.return_value = {"comments": [dict(noteId="answer", parentId="root", body="New reply")]}
        with self.assertRaisesRegex(ValueError, "changed"):
            self.review.state(dict(action="clear", revision=revision))
        self.assertEqual(review.read_threads()[0]["messages"][-1]["text"], "New reply")
        self.assertFalse(any(c.args[1] == "rm" for c in command.call_args_list))

    @patch.object(review, "command")
    def test_clear_stops_if_hunk_cannot_check_for_replies(self, command):
        self.batch("Question")
        saved = review.read_threads()
        command.side_effect = OSError("Hunk unavailable")
        with self.assertRaisesRegex(ValueError, "check for new replies"):
            self.review.state(dict(action="clear", revision=self.review.revision()))
        command.assert_called_once_with("comment", "list", "sample-session", "--type", "all")
        self.assertEqual(review.read_threads(), saved)
        self.assertEqual(self.review.threads, saved)

    @patch.object(review, "command")
    def test_clear_preserves_local_copy_if_store_cannot_be_replaced(self, command):
        self.batch("Question")
        saved = review.read_threads()
        command.return_value = {"comments": []}  # Removed directly in Hunk.
        with patch.object(Path, "replace", side_effect=OSError("Store unavailable")):
            with self.assertRaisesRegex(ValueError, "kept"):
                self.review.state(dict(action="clear", revision=self.review.revision()))
        self.assertEqual(review.read_threads(), saved)
        self.assertEqual(self.review.threads, saved)
        command.assert_called_once_with("comment", "list", "sample-session", "--type", "all")

    @patch.object(review, "command")
    def test_partial_hunk_removal_preserves_threads_for_resync(self, command):
        tid, = self.batch("Question")["threads"]
        self.review.update(dict(action="reply", id=tid, text="Answer"))
        self.review.sent[tid].append("reply")
        command.return_value = {"comments": []}
        revision = self.review.state()["revision"]
        saved = review.read_threads()
        command.side_effect = [{"comments": [{"noteId": "root"}, {"noteId": "reply"}]},
                               {}, OSError("Hunk unavailable")]
        with self.assertRaisesRegex(ValueError, "kept"):
            self.review.state(dict(action="clear", revision=revision))
        self.assertEqual(review.read_threads(), saved)
        self.assertEqual(self.review.threads, saved)
        command.side_effect = [{"comments": []}, {"result": {"applied": [{"commentId": "restored"}]}}]
        self.review.sync()
        self.assertEqual(self.review.sent[tid], ["root", "restored"])

    def changed_thread(self):
        tid = self.review.update(self.data)
        self.review.update(dict(action="reply", id=tid, text="Updated", agent=True))
        changed = {"example.html": self.source.replace("Select", "New")}
        self.review = review.Review(changed, "next-session", {})
        self.review.update(dict(action="reply", id=tid, text="Why was it changed?"))
        return tid

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_ask_on_changed_request_uses_only_saved_thread_and_never_edits(self, run, agent):
        tid = self.changed_thread()
        self.review.update(dict(self.data, text="Unrelated"))
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="idle"))
        request = dict(action="send", id=tid, count=3)
        for invalid in [dict(request, kind="change"), dict(request, kind="question"), dict(request, count=2)]:
            with self.assertRaises(ValueError):
                review.handoff(target, self.review, invalid, 18765)
        agent.assert_not_called()
        review.handoff(target, self.review, request, 18765)
        prompt = run.call_args.args[0][-1]
        self.assertIn("python3 tools/review.py --thread " + tid, prompt)
        self.assertIn("without editing", prompt)
        self.assertIn("--reply " + tid, prompt)
        self.assertNotIn("make build", prompt)
        self.assertNotIn("Why was it changed?", prompt)
        self.assertNotIn("session comment list", prompt)
        self.assertEqual(self.review.batch_status(self.review.threads[0]), "sent")
        out = io.StringIO()
        with patch("sys.argv", ["review.py", "--thread", tid]), patch("sys.stdout", out):
            review.main()
        saved, = json.loads(out.getvalue())
        self.assertEqual(saved["id"], tid)
        self.assertTrue(saved["stale"])
        self.assertEqual(saved["messages"][-1]["text"], "Why was it changed?")
        self.review.update(dict(action="reply", id=tid, text="Explanation", agent=True))
        self.assertEqual(self.review.batch_status(self.review.threads[0]), "answered")

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_mixed_batch_restricts_edits_to_current_sources(self, run, agent):
        tid = self.changed_thread()
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="idle"))
        batch = self.batch("Use the full name here.")
        current, = batch["threads"]
        batch["threads"][tid] = 3
        review.handoff(target, self.review, batch, 18765)
        prompt = run.call_args.args[0][-1]
        self.assertIn("--thread " + tid + " " + current, prompt)
        self.assertIn("For #" + tid + ", reply without editing", prompt)
        self.assertIn("make build", prompt)
        self.assertNotIn("session comment list", prompt)
        run.assert_called_once()

    @patch.object(review, "command")
    def test_reattach_replaces_location_and_preserves_conversation(self, command):
        tid = self.changed_thread()
        t = self.review.threads[0]
        messages = list(t["messages"])
        move = dict(self.data, action="reattach", id=tid, count=3, quote="New this")
        for invalid in [dict(move, count=1), dict(move, line=0), dict(move, page="other.html")]:
            with self.assertRaises(ValueError):
                self.review.update(invalid)
        self.assertEqual(self.review.threads, review.read_threads())
        self.assertTrue(t["stale"])
        command.side_effect = [
            {"result": {"applied": [{"commentId": str(i)}]}} for i in range(3)]
        result = self.review.state(move)
        self.assertEqual(result["id"], tid)
        moved, = result["threads"]
        self.assertFalse(moved["stale"])
        self.assertNotIn("kind", moved)
        self.assertEqual(moved["messages"], messages)
        self.assertEqual(moved["quote"], "New this")
        self.assertEqual(moved["previous"][-1]["quote"], self.data["quote"])
        self.assertEqual(moved["batch"], "ready")
        first = command.call_args_list[0].kwargs["comments"][0]
        self.assertEqual(first["newLine"], 2)
        self.assertIn("New this", first["rationale"])
        self.assertNotIn("Select this", first["rationale"])
        with self.assertRaises(ValueError):
            self.review.update(move)
        restored = review.Review({"example.html": self.source.replace("Select", "New")}, "new", {})
        self.assertFalse(restored.threads[0]["stale"])
        self.assertEqual(restored.threads[0]["messages"], messages)

    def test_reattach_rechecks_the_thread_and_clears_old_diagram_metadata(self):
        files = {"example.html": "<figure>\n<!-- figure: chart -->\n</figure>\n<p>Now text</p>",
                 "tools/figures.py": 'def draw():\n    label("Gateway")'}
        obj = review.Review(files, "session", {"chart": ("tools/figures.py", 1, 2)})
        tid = obj.update(dict(self.data, pin=[0.3, 0.6], figure="chart", quote="Diagram · chart / Gateway"))
        files["tools/figures.py"] = 'def draw():\n    label("New")'
        obj = review.Review(files, "other", {})
        move = dict(self.data, action="reattach", id=tid, count=1, quote="Now text", line=4)
        obj.update(dict(action="resolve", id=tid))
        with self.assertRaises(ValueError):
            obj.update(dict(move, count=2))
        obj.update(dict(action="reopen", id=tid))
        obj.update(dict(move, count=3))
        t, = obj.threads
        self.assertEqual((t["file"], t["line"]), ("src/example.html", 4))
        self.assertTrue({"pin", "compact", "renderer", "embedLine", "embed", "figure"}.isdisjoint(t))

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_followup_can_ask_about_a_current_edit_without_repeating_it(self, run, agent):
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="idle"))
        tid, = self.batch("Fix this text.")["threads"]
        self.review.threads[0]["kind"] = "change"  # Existing local review data.
        self.review.update(dict(action="reply", id=tid, text="Done", agent=True))
        self.review.update(dict(action="reply", id=tid, text="Why this choice?"))
        self.review.sent[tid].extend(["agent", "reviewer"])
        request = dict(action="send", id=tid, count=3)
        with patch.object(review, "HUNK", "/path to/hunk"):
            review.handoff(target, self.review, request, 18765)
        prompt = run.call_args.args[0][-1]
        self.assertIn("'/path to/hunk' session comment list sample-session", prompt)
        self.assertIn("latest reviewer message", prompt)
        self.assertIn("context only", prompt)
        self.assertIn("Answer questions without editing", prompt)
        self.assertEqual(self.review.threads[0]["kind"], "change")
        self.review.update(dict(action="resolve", id=tid))
        with self.assertRaises(ValueError):
            review.handoff(target, self.review, dict(request, count=4), 18765)
        run.assert_called_once()

    def test_yaml_points_to_selected_line(self):
        files = {"example.html": "<div>\n<pre><code>spec:\n  mode: example\n</code></pre></div>"}
        obj = review.Review(files, "session", {})
        obj.update(dict(self.data, delta=1, quote="mode", start=8))
        self.assertEqual(obj.threads[0]["line"], 3)

    def test_diagram_pin_points_to_unique_label_in_renderer(self):
        files = {"example.html": "<figure>\n<!-- figure: chart -->\n</figure>",
                 "tools/figures.py": 'def draw():\n    label("Gateway")'}
        obj = review.Review(files, "session", {"chart": ("tools/figures.py", 1, 2)})
        obj.update(dict(self.data, pin=[0.1, 0.7], figure="chart", quote="Diagram · chart / Gateway"))
        thread = obj.threads[0]
        self.assertEqual((thread["file"], thread["line"]), ("tools/figures.py", 2))
        self.assertEqual((thread["embed"], thread["embedLine"]), ("src/example.html", 2))

    @patch.object(review, "command")
    def test_concurrent_browser_and_hunk_replies(self, command):
        def applied(note):
            return {"result": {"applied": [{"commentId": note}]}}
        answer = {"comments": [dict(parentId="root", noteId="answer", author="Agent", body="Here")]}
        command.side_effect = [applied("root"), answer, applied("reply"), answer]
        tid = self.review.state(self.data)["id"]
        note = command.call_args.kwargs["comments"][0]
        self.assertEqual((note["filePath"], note["newLine"]), ("src/example.html", 2))
        self.assertEqual(note["summary"], self.data["text"])
        self.assertTrue(note["rationale"].endswith("\n> Select this"))
        self.assertNotIn("kind", self.review.threads[0])
        self.review.state(dict(action="reply", id=tid, text="Thanks"))
        self.assertEqual(command.call_args.kwargs["comments"][0]["replyTo"], "root")
        self.review.sync()
        self.assertEqual([m["text"] for m in review.read_threads()[0]["messages"]],
                         ["Where is this?", "Here", "Thanks"])

    @patch.dict("os.environ", HERDR_ENV="1", HERDR_SESSION="writing")
    @patch.object(review.subprocess, "run")
    def test_link_selects_only_its_herdr_recipient(self, run):
        agent = dict(agent="test", agent_status="working", pane_id="w1:pA", terminal_id="first")
        run.return_value = SimpleNamespace(stdout=json.dumps({"result": {"agent": agent}}))
        link = dict(target="w1:pA", session="writing")
        binding = review.connect(link)
        self.assertEqual(binding["pane"], "w1:pA")
        self.assertEqual(binding["session"], "writing")
        self.assertEqual(run.call_args.args[0], ["herdr", "agent", "get", "w1:pA"])
        self.assertEqual(review.connect(dict(link, key=binding["key"])), binding)
        with self.assertRaisesRegex(ValueError, "different Herdr session"):
            review.connect(dict(link, session="other"))
        agent["terminal_id"] = "replacement"
        run.return_value = SimpleNamespace(stdout=json.dumps({"result": {"agent": agent}}))
        with self.assertRaisesRegex(ValueError, "agent changed"):
            review.connect(dict(link, key=binding["key"]))
        self.assertTrue(all(call.args[0][2] == "get" for call in run.call_args_list))

    def batch(self, *messages):
        selection = {}
        for text in messages:
            tid = self.review.update(dict(self.data, text=text))
            self.review.sent[tid] = ["root"]
            selection[tid] = 1
        return dict(action="batch", threads=selection)

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_instructions_apply_to_one_send_and_stay_out_of_comments(self, run, agent):
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="idle"))
        instructions = 'Discuss first.\nUse "before" and "after" in each reply.'
        tid, = self.batch("Reword this section.")["threads"]
        single = dict(action="send", id=tid, count=1)
        batch = self.batch("Why?", "Shorten this.")
        for request in (single, batch):
            review.handoff(target, self.review, dict(request, instructions=instructions), 18765)
            argv = run.call_args.args[0]
            self.assertEqual(argv[:4], ["herdr", "agent", "prompt", target["pane"]])
            self.assertEqual(len(argv), 5)
            self.assertEqual(argv[-1].count(json.dumps(instructions)), 1)
            self.assertIn("Do not commit, publish or resolve threads", argv[-1])
            self.assertNotIn("Discuss first", review.STORE.read_text())
        review.handoff(target, self.review, self.batch("Next question"), 18765)
        self.assertNotIn("Discuss first", run.call_args.args[0][-1])

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_optional_instructions_preserve_default_and_stale_quote_rules(self, run, agent):
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="idle"))
        batch = self.batch("Change this.")
        self.review.threads[0]["stale"] = True
        review.handoff(target, self.review, dict(batch, instructions="  \n"), 18765)
        self.assertEqual(run.call_args.args[0][-1],
                         review.review_prompt(self.review.threads, "sample-session", 18765))
        prompt = review.review_prompt(self.review.threads, "sample-session", 18765, "Be concise.")
        self.assertIn("Be concise.", prompt)
        self.assertIn("reply without editing", prompt)
        self.assertNotIn("make build", prompt)

    @patch.object(review, "herdr_agent")
    def test_invalid_instructions_do_not_dispatch(self, agent):
        batch = self.batch("Why?")
        for value in (None, [], "x" * 8001, "invalid\0text"):
            with self.subTest(value=type(value)), self.assertRaisesRegex(ValueError, "instructions"):
                review.handoff(dict(pane="w1:p1"), self.review, dict(batch, instructions=value), 18765)
        agent.assert_not_called()
        self.assertEqual(self.review.batch_status(self.review.threads[0]), "ready")

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_mixed_batch_uses_one_prompt_and_requests_distinct_replies(self, run, agent):
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="idle"))
        batch = self.batch("Why the delay?", "Shorten the summary.", "Maybe this?")
        excluded, = self.batch("Do something else.")["threads"]
        for t, kind in zip(self.review.threads, ["question", "change"]):
            t["kind"] = kind  # A batch can include old and new comments.
        review.handoff(target, self.review, batch, 18765)
        run.assert_called_once()
        prompt = run.call_args.args[0][-1]
        for tid in batch["threads"]:
            self.assertIn("#" + tid, prompt)
        self.assertNotIn(excluded, prompt)
        for thread in self.review.threads:
            self.assertNotIn(thread["messages"][0]["text"], prompt)
        self.assertIn("latest reviewer message", prompt)
        self.assertIn("Answer questions without editing", prompt)
        self.assertIn("clearly requested local documentation changes", prompt)
        self.assertIn("ask for clarification", prompt)
        self.assertIn("each thread", prompt)
        self.assertIn("Do not commit, publish or resolve threads", prompt)
        self.assertEqual(prompt.count("make build"), 1)
        self.assertEqual(prompt.count("make check"), 1)
        with self.assertRaises(ValueError):
            review.handoff(target, self.review, batch, 18765)
        run.assert_called_once()

    @patch.object(review, "herdr_agent")
    def test_reject_entire_batch_if_any_thread_is_ineligible(self, agent):
        batch = self.batch("What?", "Add examples.")
        thread = self.review.threads[-1]
        tid = thread["id"]
        for update in [dict(resolved=True), dict(dispatched=1)]:
            with patch.dict(thread, update), self.assertRaises(ValueError):
                review.handoff({}, self.review, batch, 18765)
        for threads in ({}, {"unknown": 1}, {tid: 2}, {tid: True}, [tid]):
            with self.assertRaises(ValueError):
                review.handoff({}, self.review, dict(batch, threads=threads), 18765)
        self.review.sent.pop(tid)
        with self.assertRaises(ValueError):
            review.handoff({}, self.review, batch, 18765)
        agent.assert_not_called()

    def test_unanswered_followups_and_reopens_are_eligible(self):
        batch = self.batch("Where?")
        tid = next(iter(batch["threads"]))
        t = self.review.threads[0]
        self.assertEqual(self.review.batch_status(t), "ready")
        for who, expected in [(True, "answered"), (False, "ready")]:
            self.review.update(dict(id=tid, action="reply", text="Follow up", agent=who))
            self.assertEqual(self.review.batch_status(t), "unavailable")
            self.review.sent[tid].append("reply")
            self.assertEqual(self.review.batch_status(t), expected)
        for action, expected in [("resolve", "unavailable"), ("reopen", "ready")]:
            self.review.update(dict(id=tid, action=action))
            self.review.sent[tid].append(action)
            self.assertEqual(self.review.batch_status(t), expected)

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_busy_batch_waits_for_same_pane_and_survives_rebuild(self, run, agent):
        batch = self.batch("What?", "Update this.")
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="working"))
        review.handoff(target, self.review, dict(batch, instructions="Replies only."), 18765)
        self.assertTrue(all(self.review.batch_status(t) == "queued" for t in self.review.threads))
        self.assertNotIn("Replies only.", review.STORE.read_text())
        with self.assertRaisesRegex(ValueError, "selection changed"):
            review.handoff(target, self.review, batch, 18765)
        restored = review.Review({"example.html": "\n" + self.source}, "rebuilt", {})
        restored.sent = self.review.sent.copy()
        for state in (dict(agent_status="working"), dict(agent_status="blocked"),
                      dict(agent_status="unknown"), dict(agent_status="idle", interactive_ready=False)):
            agent.return_value = (target, state)
            review.deliver_pending(restored, 18765)
        run.assert_not_called()
        agent.return_value = (target, dict(agent_status="idle"))
        review.deliver_pending(restored, 18765)
        review.deliver_pending(restored, 18765)
        run.assert_called_once()
        prompt = run.call_args.args[0][-1]
        self.assertIn("Replies only.", prompt)
        self.assertIn("comment list rebuilt", prompt)
        self.assertTrue(all("#" + tid in prompt for tid in batch["threads"]))
        self.assertTrue(all(t["dispatched"] == 1 for t in review.read_threads()))
        self.assertEqual(restored.queue.jobs, [])
        self.assertNotIn("Replies only.", restored.queue.path.read_text())

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_queue_fifo_and_cancel(self, run, agent):
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="working"))
        first, second, third = [self.batch(msg) for msg in ("One", "Two", "Three")]
        for batch in (first, second, third):
            tid, = batch["threads"]
            review.handoff(target, self.review, dict(action="send", id=tid, count=1), 18765)
        with patch.object(review, "command", return_value={"comments": []}):
            jobs = self.review.state()["queue"]
            self.assertEqual(len(jobs), 3)
            self.review.state(dict(action="cancel", job=jobs[1]["id"]))
            with self.assertRaises(ValueError):
                self.review.state(dict(action="cancel", job=jobs[1]["id"]))
        self.assertEqual(self.review.batch_status(self.review.threads[1]), "ready")
        agent.return_value = (target, dict(agent_status="done"))
        review.deliver_pending(self.review, 18765)
        self.assertEqual(run.call_count, 1)
        review.deliver_pending(self.review, 18765)
        self.assertEqual(run.call_count, 2)
        for call, selection in zip(run.call_args_list, [first, third]):
            self.assertIn(next(iter(selection["threads"])), call.args[0][-1])

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_idle_status_from_before_previous_send_does_not_dispatch_twice(self, run, agent):
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="idle", state_change_seq=7))
        with patch.object(review.time, "monotonic", return_value=10):
            review.handoff(target, self.review, self.batch("First"), 18765)
            review.handoff(target, self.review, self.batch("Second"), 18765)
            review.deliver_pending(self.review, 18765)
        run.assert_called_once()
        self.assertEqual(len(self.review.queue.jobs), 1)
        agent.return_value = (target, dict(agent_status="idle", state_change_seq=9))
        review.deliver_pending(self.review, 18765)
        self.assertEqual(run.call_count, 2)

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_poll_waits_for_current_build_and_hunk_sync(self, run, agent):
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="working"))
        review.handoff(target, self.review, self.batch("Why?"), 18765)
        agent.return_value = (target, dict(agent_status="idle"))
        server = SimpleNamespace(review=self.review, lock=review.threading.Lock(), server_port=18765,
                                 error="Rebuild failed", next_delivery=0)
        review.Server.try_delivery(server)
        server.error = ""
        with patch.object(self.review, "state", return_value={"connected": False}):
            review.Server.try_delivery(server)
        run.assert_not_called()
        server.next_delivery = 0
        with patch.object(review, "command", return_value={"comments": []}):
            review.Server.try_delivery(server)
        run.assert_called_once()
        self.assertEqual(self.review.queue.jobs, [])

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_different_panes_do_not_block_or_redirect_each_other(self, run, agent):
        target, other = dict(pane="w1:p1"), dict(pane="w1:p2")
        for identity in (target, other):
            agent.return_value = (identity, dict(agent_status="working"))
            review.handoff(identity, self.review, self.batch("Any suggestions?"), 18765)
        agent.side_effect = lambda pane: (dict(pane=pane), dict(agent_status="working" if pane == "w1:p1" else "idle"))
        review.deliver_pending(self.review, 18765)
        self.assertEqual(run.call_args.args[0][3], "w1:p2")
        agent.side_effect = None
        agent.return_value = (dict(target, key="replacement"), dict(agent_status="idle"))
        review.deliver_pending(self.review, 18765)
        agent.return_value = (target, dict(agent_status="idle"))
        review.deliver_pending(self.review, 18765)
        run.assert_called_once()
        self.assertIn("changed", self.review.queue.jobs[0]["issue"])

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_changed_thread_or_source_stops_the_whole_queued_batch(self, run, agent):
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="working"))
        batch = self.batch("Question", "Edit this.")
        review.handoff(target, self.review, batch, 18765)
        refreshed = review.Review({"example.html": self.source.replace("Select", "Change")}, "new", {})
        agent.return_value = (target, dict(agent_status="idle"))
        review.deliver_pending(refreshed, 18765)
        self.assertTrue(refreshed.queue.jobs[0]["issue"])
        refreshed.update(dict(action="cancel", job=refreshed.queue.jobs[0]["id"]))
        agent.return_value = (target, dict(agent_status="working"))
        review.handoff(target, refreshed, batch, 18765)
        refreshed.update(dict(action="reply", id=next(iter(batch["threads"])), text="Actually, leave as is."))
        agent.return_value = (target, dict(agent_status="idle"))
        review.deliver_pending(refreshed, 18765)
        self.assertTrue(refreshed.queue.jobs[0]["issue"])
        run.assert_not_called()

    @patch.object(review, "herdr_agent")
    @patch.object(review.subprocess, "run")
    def test_unconfirmed_delivery_never_retries_even_after_restart(self, run, agent):
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="idle"))
        run.side_effect = review.subprocess.TimeoutExpired("herdr", 8)
        review.handoff(target, self.review, self.batch("What?", "Update this."), 18765)
        restored = review.Review(self.files, "restart", {})
        restored.sent = self.review.sent.copy()
        review.deliver_pending(restored, 18765)
        self.assertIn("unconfirmed", restored.queue.jobs[0]["issue"])
        self.assertTrue(all("dispatched" not in t for t in restored.threads))
        run.assert_called_once()

    @patch.object(review, "herdr_agent")
    @patch.object(review, "command")
    def test_clear_cancels_pending_sends_and_requires_current_queue(self, command, agent):
        command.return_value = {"comments": []}
        batch = self.batch("Edit this.")
        revision = self.review.revision()
        target = dict(pane="w1:p1")
        agent.return_value = (target, dict(agent_status="working"))
        review.handoff(target, self.review, batch, 18765)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.review.state(dict(action="clear", revision=revision))
        self.review.state(dict(action="clear", revision=self.review.revision()))
        self.assertEqual(self.review.queue.jobs, [])
        self.assertEqual(review.Review(self.files, "restart", {}).queue.jobs, [])

    @patch.dict("os.environ", HERDR_ENV="1")
    @patch.object(review.subprocess, "run")
    def test_single_handoff_checks_recipient_and_never_replays_sent_work(self, run):
        agent = dict(agent="test", agent_status="idle", pane_id="w1:p1", terminal_id="current")
        run.side_effect = lambda *args, **kwargs: SimpleNamespace(
            stdout=json.dumps({"result": {"agent": agent}}))
        target, _ = review.herdr_agent("w1:p1")
        tid, = self.batch("Use this heading.")["threads"]
        request = dict(action="send", id=tid, count=1)
        review.handoff(target, self.review, request, 18765)
        argv = run.call_args.args[0]
        self.assertEqual(argv[:4], ["herdr", "agent", "prompt", "w1:p1"])
        self.assertIn("latest reviewer message", argv[4])
        self.assertNotIn("Use this heading.", argv[4])
        with self.assertRaises(ValueError):
            review.handoff(target, self.review, request, 18765)
        self.review.update(dict(action="reply", id=tid, text="Changed", agent=True))
        self.review.sent[tid].append("agent")
        with self.assertRaises(ValueError):
            review.handoff(target, self.review, dict(request, count=2), 18765)
        agent["terminal_id"] = "replaced"
        another, = self.batch("Why?")["threads"]
        with self.assertRaisesRegex(ValueError, "agent changed"):
            review.handoff(target, self.review, dict(request, id=another), 18765)
        self.assertEqual(run.call_args.args[0][2], "get")

    def test_reopening_does_not_repeat_an_edit_or_forward_an_agent_answer(self):
        for replied in (True, False):
            tid, = self.batch("Use a shorter example.")["threads"]
            thread = self.review.threads[-1]
            thread["dispatched"] = 1
            if replied:
                self.review.update(dict(action="reply", id=tid, text="Done.", agent=True))
                self.review.sent[tid].append("answer")
            for action in ("resolve", "reopen"):
                self.review.update(dict(action=action, id=tid))
                self.review.sent[tid].append(action)
            self.assertEqual(self.review.batch_status(thread), "answered" if replied else "sent")

    @patch.object(review, "command")
    def test_legacy_labels_survive_without_classifying_followups(self, command):
        tid = self.review.update(self.data)
        self.review.threads[0]["kind"] = "question"
        self.review.save()
        restored = review.Review(self.files, "after-restart", {})
        restored.update(dict(action="reply", id=tid, text="Now add that example."))
        command.side_effect = [
            {"result": {"applied": [{"commentId": str(i)}]}} for i in range(2)]
        restored.sync()
        self.assertEqual(restored.threads[0]["kind"], "question")
        self.assertEqual(command.call_args_list[0].kwargs["comments"][0]["summary"], self.data["text"])
        self.assertEqual(restored.batch_status(restored.threads[0]), "ready")


if __name__ == "__main__":
    unittest.main()
