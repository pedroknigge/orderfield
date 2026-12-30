import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tests.test_direct_core import FALSE, OF, TRUE, Base



class Need(Base):
    def test_a_line_with_a_source_asks_for_its_requirements(self):
        out = self.of("start", text="copy https://example.com/rooms/1 exactly\nin English\n")
        self.assertIn("next   L1 points to a source", out)
        out = self.of("need", "L1", "two bedrooms", "a red sofa in the living room", "--from", "photo 3")
        self.assertIn("[ ] L1.2 a red sofa in the living room  [from: photo 3]", out)
        self.assertIn("0/3 lines", out)
        self.of("need", "L1", "a red sofa in the living room", "a camera path", "--from", "message")
        self.of("prove", "L1.1-L1.2,L2", TRUE)
        self.assertIn("NOT CLOSED: L1.3", self.of("close", rc=1))

    def test_an_added_requirement_keeps_the_proofs_and_opens_a_closed_field(self):
        self.of("start", "--no-loop", text="a\n")
        self.of("need", "L1", "x")
        self.of("prove", "L1.1", TRUE)
        self.of("close")
        out = self.of("need", "L1", "y")
        self.assertIn("[x] L1.1", out)
        self.assertIn("NOT CLOSED: L1.2", self.of("close", rc=1))

    def test_new_is_start_new_and_a_closed_request_says_so(self):
        self.of("start", "--no-loop", text="a\n")
        out = self.of("new", "--no-loop", text="b\n")
        self.assertIn("also open here, for another session: request 1", out)
        os.environ["OF_REQUEST"] = "2"  # this environment has no session id
        self.addCleanup(os.environ.pop, "OF_REQUEST")
        self.of("prove", "L1", TRUE)
        self.of("close")
        out = self.of("resume", "2")
        self.assertIn("\nCLOSED ", out)
        self.assertIn("next   nothing; this request is closed", out)

    def test_a_closed_request_with_a_stored_talk_has_no_next_step(self):
        self.of("start", "--no-loop", text="do it\n")
        (self.d / ".orderfield/sources").mkdir()
        (self.d / ".orderfield/sources/chat.md").write_text("USER: plan\n")
        with open(self.log(), "a") as f:
            f.write('{"t": 1, "k": "chat", "messages": 1}\n')
        self.assertIn("Store what the user asked", self.of("resume"))
        self.of("prove", "L1", TRUE)
        self.of("close")
        out = self.of("resume")
        self.assertIn("next   nothing; this request is closed", out)
        self.assertNotIn("Store what", out)

    def test_new_words_for_one_requirement_keep_the_others(self):
        self.of("start", "--no-loop", text="build the flat\n")
        self.of("need", "L1", "sofa is grey", "floor is white", "door is oak", "--from", "p1")
        self.of("prove", "L1", TRUE)
        out = self.of("amend", "--changes", "L1.1", text="make the sofa blue\n")
        self.assertNotIn("sofa is grey", out)
        self.assertIn("[x] L1.2 floor is white", out)
        self.assertIn("2/3 lines", out)
        out = self.of("amend", "--changes", "L1", text="forget the flat\n")
        self.assertIn("L1.2-L1.3 are open again", out)
        self.assertIn("[ ] L1.2 floor is white", out)
        self.of("need", "--drop", "L1.2-3", "no flat")
        self.of("prove", "L1,L3,L5", TRUE)
        self.assertIn("L1.3 door is oak  [from: p1]: no flat", self.of("close"))

    def test_a_dropped_requirement_can_come_back(self):
        self.of("start", text="a\n")
        self.of("need", "L1", "floor is white", "sofa is grey")
        self.of("need", "--drop", "L1.1", "wrong")
        self.assertIn("[ ] L1.3 floor is white", self.of("need", "L1", "floor is white"))

    def test_a_wrong_decision_goes_away(self):
        self.of("start", text="a\n")
        self.of("keep", "port 3000")
        self.of("keep", "port 4000")
        self.assertIn("2 decisions", self.of("keep", "--drop", "port", rc=2))
        self.of("keep", "--drop", "3000")
        out = self.of("resume")
        self.assertIn("- port 4000", out)
        self.assertNotIn("3000", out)

    def test_a_range_can_end_requirements_and_open_lines(self):
        self.of("start", text="a\nb\n")
        self.of("need", "L1", "first rule", "second rule", "--from", "chat")
        self.of("prove", "L1-L2", TRUE)
        out = self.of("amend", "--changes", "L1.2-L2", text="new words\n")
        self.assertIn("[x] L1.1", out)
        self.assertNotIn("L1.2 second", out)
        self.assertIn("[ ] L2 b", out)

    def test_a_lost_line_of_the_log_does_not_stop_it(self):
        self.of("start", text="a\n")
        self.of("need", "L1", "first rule", "--from", "chat")
        self.of("need", "L1", "second rule", "--from", "chat")
        self.of("amend", "--changes", "L1.2", text="new words\n")
        rows = self.log().read_text().split("\n")
        self.log().write_text("\n".join(["{", *rows[2:]] if '"need"' in rows[0] else [rows[0], rows[1][:30], *rows[2:]]))
        self.assertIn("new words", self.of("resume"))

    def test_the_same_words_after_the_work_are_new_words(self):
        self.of("start", "--no-loop", text="a\n")
        self.of("amend", text="the header is wrong\n")
        self.assertIn("nothing was added", self.of("amend", text="the header is wrong\n"))
        self.of("keep", "a choice")
        self.assertNotIn("nothing was added", self.of("amend", text="the header is wrong\n"))
        self.of("prove", "L1-L5", TRUE)
        self.of("close")
        self.assertIn("[ ] L7 the header is wrong", self.of("amend", text="the header is wrong\n"))

    def test_a_closed_request_stays_as_it_was(self):
        self.of("start", "--no-loop", text="a\n")
        (self.d / "render.png").write_text("1")
        self.of("note", "L1", "it is grey", "--evidence", "render.png")
        self.of("close")
        (self.d / "render.png").write_text("2")
        out = self.of("resume")
        self.assertIn("[n] L1", out)
        self.assertNotIn("look again", out)
        self.assertIn("NOT CLOSED: L1", self.of("close", rc=1))  # a new close looks at it

    def test_the_complete_words_select_a_decision(self):
        self.of("start", text="a\n")
        self.of("keep", "Use red")
        self.of("keep", "Use red for the header")
        self.of("keep", "--drop", "Use red")
        self.assertIn("- Use red for the header", self.of("resume"))
        self.assertNotIn("- Use red\n", self.of("resume"))

    def test_an_exception_stays_when_the_line_gets_requirements(self):
        self.of("start", "--no-loop", text="update all\n")
        self.of("note", "--except", "L1", "left-pad: no new version")
        self.of("need", "L1", "wrong", "--from", "chat")
        self.of("need", "--drop", "L1.1", "wrong")
        self.of("split", "L1", "update react", "update vue")  # a dropped requirement does not count
        self.of("prove", "L1", TRUE)
        self.assertIn("left-pad", (self.d / ".orderfield/REQUIREMENTS.md").read_text())
        self.assertIn("L1: left-pad: no new version", self.of("close"))

    def test_the_user_can_cancel_a_request(self):
        self.of("start", text="a\nb\n")
        self.assertIn("ABANDONED by the user: stop this", self.of("close", "--abandon", "stop this"))
        self.assertIn("next   nothing", self.of("resume"))
        self.of("start", text="c\n")
        self.assertTrue((self.d / ".orderfield/done/1/ORDER.md").exists())
        self.assertIn("only the user", self.of("close", "--abandon", " ", rc=2))

    def test_the_end_of_the_loop_does_not_open_a_closed_request(self):
        self.of("start", "--loop", text="a\n")
        self.of("close", "--abandon", "stop this")
        self.of("loop", "--off", "no loop")
        self.assertIn("ABANDONED", self.of("resume"))

    def test_a_plan_with_the_name_chat_does_not_replace_the_talk(self):
        self.of("start", text="do chat.md\n")
        talk = self.d / ".orderfield/sources/chat.md"
        talk.parent.mkdir(exist_ok=True)
        talk.write_text("the talk")
        (self.d / "chat.md").write_text("- the menu has espresso\n")
        self.of("plan", "chat.md")
        self.assertEqual(talk.read_text(), "the talk")

    def test_the_lines_of_a_plan_as_of_prints_them(self):
        self.of("start", text="do plan.md\n")
        (self.d / "plan.md").write_text("# iOS\n- Add login\n# Android\n- Add login\nblue\n- item two\nred\n")
        self.assertIn("no requirement has lines 4-5,7", self.of("plan", "plan.md"))
        self.of("keep", "context", "--from", "plan.md:5,7")
        self.assertIn("no requirement has lines 4\n", self.of("status"))
        for _ in range(2):  # the same command again adds nothing
            out = self.of("need", "L1", "--from", "plan.md:4", "Add login")
        self.assertNotIn("no requirement has", out)
        self.assertEqual(out.count("Add login"), 2)

    def test_a_text_that_looks_like_an_option_is_not_lost(self):
        self.of("start", text="a tool\n")
        for a in (("-h prints the usage",), ("it is fast", "--from=FILE reads FILE")):
            self.assertIn("looks like an option", self.of("need", "L1", *a, rc=2))
        self.assertIn("L1.1 -h prints the usage", self.of("need", "L1", "--from", "chat", "--", "-h prints the usage"))
        if os.name != "nt":
            self.assertIn("not UTF-8", self.of("keep", os.fsdecode(b"caf\xe9"), rc=2))

    def test_the_evidence_is_in_the_directory_of_the_command(self):
        self.of("start", text="a\n")
        (self.d / "web").mkdir()
        (self.d / "shot.png").write_text("another")
        (self.d / "web/shot.png").write_text("this")
        self.of("note", "L1", "blue", "--evidence", "shot.png", cwd=self.d / "web")
        self.assertIn("L1: web/shot.png", self.of("resume"))

    def test_a_short_item_of_a_plan_is_a_requirement(self):
        self.of("start", text="do plan.md\n")
        (self.d / "plan.md").write_text("- Login\n- 2 doors\n- **\n")
        out = self.of("plan", "plan.md")
        self.assertIn("L1.1 Login", out)
        self.assertIn("L1.2 2 doors", out)
        self.assertNotIn("L1.3", out)

    def test_a_requirement_needs_evidence_and_a_changed_file_opens_it(self):
        self.of("start", "--no-loop", text="a\n")
        self.of("need", "L1", "the sofa is red", "--from", "photo 3")
        self.assertIn("--evidence", self.of("note", "L1.1", "it is red", rc=2))
        (self.d / "render.png").write_bytes(b"1")
        self.of("note", "L1.1", "red, as in photo 3", "--evidence", "render.png")
        self.assertIn("red, as in photo 3 (render.png)", self.of("close"))
        self.assertIn("**seen** the sofa is red", (self.d / ".orderfield/REQUIREMENTS.md").read_text(encoding="utf-8"))
        (self.d / "render.png").write_bytes(b"2")
        self.assertIn("[n] L1.1", self.of("status"))  # a closed request stays as it was
        self.of("close", rc=1)
        self.of("amend", text="b\n")
        self.assertIn("[ ] L1.1", self.of("status"))

    def test_a_dropped_requirement_is_told_at_the_end_and_keeps_its_number(self):
        self.of("start", "--no-loop", text="a\n")
        self.of("need", "L1", "x", "y")
        self.of("need", "--drop", "L1.1", "the photo shows another flat")
        self.of("prove", "L1.2", TRUE)
        self.assertIn("L1.1 x: the photo shows another flat", self.of("close"))
        self.of("need", "--drop", "L1", "why", rc=2)

    def test_a_proof_in_a_temporary_directory_is_refused(self):
        self.of("start", text="a\n")
        with tempfile.NamedTemporaryFile(suffix=".py") as t:
            self.assertIn("temporary directory", self.of("prove", "L1", f'"{sys.executable}" {t.name}', rc=2))
        (self.d / "t.py").touch()
        self.of("prove", "L1", f'"{sys.executable}" {self.d / "t.py"}')
        with tempfile.TemporaryDirectory() as t:
            for _ in range(2):  # the command makes this file itself
                self.of("prove", "L1", f"cp t.py {t}/out && cmp t.py {t}/out")

    def test_decisions_are_in_resume(self):
        self.of("start", text="a\n")
        self.of("keep", "1 unit is 1 m", "--from", "plan.md")
        self.assertIn("- 1 unit is 1 m  [from: plan.md]", self.of("resume"))

    def test_each_line_of_a_plan_needs_a_requirement(self):
        (self.d / "plan.md").write_text("# Plan\nUse metric units.\n\n## Phase 1\n- Build the walls,\n  3.27 m high\n- [ ] Add 2 windows\n\n| Hall | 4.7 m |\n", encoding="utf-8")
        self.of("start", "--no-loop", text="hello\ndo plan.md\n")
        out = self.of("plan", "plan.md")
        self.assertIn("[ ] L2.1 Build the walls, 3.27 m high  [from: plan.md:5-6]", out)
        self.assertIn("[ ] L2.2 Add 2 windows  [from: plan.md:7]", out)
        self.assertIn("no requirement has lines 2,9", out)
        self.of("need", "L2", "the hall is 4.7 m", "--from", "plan.md:9")
        self.of("prove", "L1-L2", TRUE)
        self.assertIn("plan.md lines 2", self.of("close", rc=1))
        self.of("keep", "metric units", "--from", "plan.md:2")
        self.of("close")
        (self.d / "plan.md").write_text("- Build the walls,\n  3.27 m high\n- Add 2 windows\n- Add a door\n", encoding="utf-8")
        self.assertNotIn("plan.md changed", self.of("status"))  # the request is closed
        self.of("amend", text="and the new plan\n")
        self.assertIn("plan.md changed", self.of("status"))
        out = self.of("plan", "plan.md", "--line", "L2")
        self.assertIn("[x] L2.1", out)
        self.assertIn("[ ] L2.4 Add a door", out)


    def test_a_changed_plan_is_read_again_only_where_it_changed(self):
        plan = self.d / "plan.md"
        plan.write_text("Intro prose here.\n- The page has a login form\n")
        self.of("start", text="Do plan.md\n")
        self.of("plan", "plan.md")
        self.of("keep", "context", "--from", "plan.md:1")
        plan.write_text("All traffic uses HTTPS.\n- The page has a login form\nIntro prose here.\n")
        self.assertIn("no requirement has lines 1\n", self.of("plan", "plan.md"))
        self.of("prove", "L1.1", TRUE)
        self.assertIn("plan.md lines 1", self.of("close", rc=1))

    def test_a_later_line_that_names_the_plan_gets_only_its_new_items(self):
        plan = self.d / "plan.md"
        plan.write_text("- a login form\n- a logout button\n- a map\n")
        self.of("start", text="Do the plan\n")
        self.of("plan", "plan.md")
        self.of("prove", "L1", TRUE)
        self.of("need", "--drop", "L1.3", "the user said no")
        self.of("amend", text="I added one item to plan.md\n")
        plan.write_text("- a login form\n- a logout button\n- a map\n- a search box\n")
        out = self.of("plan", "plan.md")
        self.assertIn("[ ] L3.1 a search box", out)
        self.assertEqual([out.count(x) for x in ("a login form", "a logout button", "a map")], [1, 1, 0])
        self.assertIn("a map", self.of("plan", "plan.md", "--line", "L3"))  # the leader puts a dropped item below this line

    @unittest.skipIf(os.name == "nt" or os.name == "posix" and os.getuid() == 0, "POSIX permissions")
    def test_a_file_that_cannot_be_read_does_not_stop_the_request(self):
        for name in ("plan.md", "shot.png"):
            (self.d / name).write_text("- a map\n")
        self.of("start", text="Do plan.md\nlook\n")
        self.of("plan", "plan.md")
        self.of("note", "L2", "grey", "--evidence", "shot.png")
        for name in ("plan.md", "shot.png"):
            (self.d / name).chmod(0)
        for verb in ("status", "resume"):
            self.assertIn("[ ] L2 look", self.of(verb))
        self.assertIn("cannot read it", self.of("note", "L2", "grey", "--evidence", "shot.png", rc=2))
        self.assertIn("no such file", self.of("plan", "plan.md", rc=2))

    @unittest.skipIf(os.name == "nt", "Windows has a limit for the complete path")
    def test_a_plan_can_have_a_long_path(self):
        d = self.d / "/".join(x * 90 for x in "abc")
        d.mkdir(parents=True)
        (d / "plan.md").write_text("Intro prose.\n- a map\n")
        self.of("start", text="Do the plan\n")
        self.assertIn("L1.1 a map", self.of("plan", str(d / "plan.md")))
        self.of("keep", "context", "--from", f"{(d / 'plan.md').relative_to(self.d)}:1")
        (d / "plan.md").write_text("Intro prose.\n- a map\n- a door\n")
        self.assertNotIn("no requirement has", self.of("plan", str(d / "plan.md")))  # the copy of the earlier version was read

    def test_a_rule_below_a_heading_is_no_text(self):
        (self.d / "plan.md").write_text("# Shop\n\n## Add a login form\n---\n## Add a search box\n***\n## Example\n```sh\n```\n- the page is blue\n## Colors\n```\nred\n```\n")
        self.of("start", text="Do plan.md\n")
        self.assertIn("no requirement has lines 3,5,13\n", self.of("plan", "plan.md"))

    def test_a_cut_plan_is_read_again(self):
        plan = self.d / "plan.md"
        plan.write_text("Intro prose here.\n- The page has a login form\n")
        self.of("start", text="Do plan.md\n")
        self.of("plan", "plan.md")
        self.of("keep", "context", "--from", "plan.md:1")
        plan.write_text("The API must refuse old tokens.\n- The page has a login form\n")
        (self.d / ".orderfield/sources/plan.md").write_bytes(plan.read_bytes())  # a cut after the copy
        self.assertIn("no requirement has lines 1\n", self.of("plan", "plan.md"))

    def test_a_heading_after_a_block_with_other_fences_is_read(self):
        (self.d / "plan.md").write_text("- alpha\n~~~\n```\n~~~\n## Support dark mode\n\n  ## Support print\n")
        self.of("start", text="Do plan.md\n")
        self.assertIn("no requirement has lines 5,7\n", self.of("plan", "plan.md"))

    def test_each_plan_goes_to_the_line_that_names_it(self):
        for name in ("a.md", "b.md", "plan.md"):
            (self.d / name).write_text(f"- item of {name}\n")
        self.of("start", text="do a.md\ndelete old-plan.md and old/plan.md\ndo b.md, then plan.md.\n")
        out = self.of("plan", "a.md", "b.md", "plan.md")
        for text in ("L1.1 item of a.md", "L3.1 item of b.md", "L3.2 item of plan.md"):
            self.assertIn(text, out)

    @unittest.skipIf(os.name == "nt", "links need a privilege")
    def test_evidence_that_is_a_link_opens_the_line_if_its_target_changes(self):
        self.of("start", text="look at it\n")
        for n in "12":
            (self.d / f"r{n}.txt").write_text(n)
        (self.d / "latest.txt").symlink_to("r1.txt")
        self.of("note", "L1", "good", "--evidence", "latest.txt")
        (self.d / "latest.txt").unlink()
        (self.d / "latest.txt").symlink_to("r2.txt")
        self.assertIn("[ ] L1", self.of("status"))
        self.assertIn("give the reason", self.of("note", "L1", " ", rc=2))

    def test_a_plan_is_stored_in_one_event(self):
        plan = self.d / "plan.md"
        plan.write_text("- a login form\n- a logout button\nThe API must refuse old tokens.\n")
        self.of("start", text="Do plan.md\n")
        before = self.log().read_bytes()
        self.of("plan", "plan.md")
        self.assertEqual(self.log().read_bytes().removeprefix(before).count(b"\n"), 1)  # so a cut stores all of it or nothing
        self.assertIn("lines 3", self.of("status"))

    def test_an_amend_of_1_15_removed_the_requirements(self):
        self.of("start", text="furnish the room\n")
        self.of("need", "L1", "a grey sofa", "a glass table")
        self.of("amend", "--changes", "L1", text="only one thing\n")
        rows = [json.loads(x) for x in self.log().read_text().splitlines()]
        rows[-1].pop("ends")
        self.log().write_text("".join(json.dumps(x) + "\n" for x in rows))
        self.of("need", "L1", "a wooden bench")
        out = self.of("prove", "L1.1", TRUE) + self.of("resume")
        self.assertIn("[x] L1.1 a wooden bench", out)
        self.assertNotIn("sofa", out)

    def test_only_requirements_can_be_dropped(self):
        self.of("start", "--no-loop", text="a\nb\n")
        for line in ("L1", "L2"):
            self.of("need", line, "one " + line, "two " + line)
        for spec in ("L1.1,L2", "L1-L2.1", "L2"):
            self.of("need", "--drop", spec, "why", rc=2)
        self.of("prove", "L1-L2", TRUE)
        self.of("close")
        self.of("need", "--drop", "L1.1-L1.2", "gone")
        self.assertNotIn("CLOSED", self.of("status").replace("NOT CLOSED", ""))

    def test_a_case_starts_with_its_line(self):
        sys.path.insert(0, os.path.dirname(OF))
        from direct.core import Field
        from direct.loop import read
        self.of("start", text="the door is blue\nthe floor is white\n")
        text = "# LINE: L1\n# RULE: door is blue\n# WHY: red\ncat <<'X'\n# LINE: L2\n# RULE: floor is white\nX\n"
        self.assertEqual(read(Field(self.d / ".orderfield"), text), (1, "door is blue", "red"))

    def test_a_line_that_loses_its_requirements_is_open(self):
        self.of("start", text="context\nbuild the flat\n")
        self.of("prove", "L2", TRUE)
        self.of("need", "L2", "a grey sofa")
        self.assertRegex(self.of("amend", "--changes", "L2.1", text="no sofa, a bench\n"), r"\[ \] L2 build the flat.*L4")
        self.of("note", "L1", "context")
        self.of("need", "L1", "a white floor")
        self.assertIn("[ ] L1 ", self.of("need", "--drop", "L1.1", "wrong list"))

    def test_no_line_of_a_plan_is_lost(self):
        (self.d / "docs").mkdir()
        (self.d / "plan.md").write_text("# Shop\n\nThe price is 20 EUR.\n\n- add the login page\n#42 The export button goes.\n")
        (self.d / "docs/plan.md").write_text("# Manual\n\n- write the manual pages\n- add the login page\n")
        self.of("start", text="do the plans\n")
        self.of("plan", "plan.md")
        out = self.of("plan", "docs/plan.md")
        self.assertIn("plan.md: no requirement has lines 3,6", out)  # docs/plan.md:3 is another line
        self.assertIn("add the login page  [from: docs/plan.md:4]", out)
        self.of("keep", "context", "--from", "./plan.md:3")
        self.assertIn("plan.md: no requirement has lines 6", self.of("status"))
        self.of("keep", "--drop", "context")
        self.assertIn("lines 3,6", self.of("status"))

    def test_a_second_copy_of_an_item_in_a_changed_plan_is_new(self):
        (self.d / "plan.md").write_text("## Login\n- Write unit tests\n")
        self.of("start", text="do plan.md\n")
        self.of("plan", "plan.md")
        (self.d / "plan.md").write_text("## Login\n- Write unit tests\n\n## Payment\n- Write unit tests\n")
        self.assertIn("no requirement has lines 5", self.of("plan", "plan.md"))

    def test_the_plans_of_the_project_directory(self):
        (self.d / "plan.md").write_text("Run this:\n\n```npm test```\n\n- the price is 2 euro\n")
        self.of("start", text="do the plans\n")
        out = self.of("plan", ".")
        self.assertIn("the price is 2 euro", out)
        self.assertIn("plan.md: no requirement has lines 1,3", out)
        self.assertNotIn(".orderfield/", out)

    def test_a_directory_with_no_plan_is_refused(self):
        (self.d / "plans").mkdir()
        (self.d / "plans/plan.txt").write_text("- the menu has espresso\n")
        self.of("start", text="do plans\n")
        self.assertIn("no .md file: plans", self.of("plan", "plans", rc=2))

    @unittest.skipIf(os.name == "nt", "POSIX shell")
    def test_a_plan_that_comes_while_the_proofs_run_stops_the_close(self):
        self.of("start", "--no-loop", text="do it\n")
        (self.d / "plan.md").write_text("The price is 12 euro.\n")
        self.of("prove", "L1", f'[ -f go ] || exit 0; "{sys.executable}" "{OF}" plan plan.md; test -f plan.md')
        (self.d / "go").touch()
        self.assertIn("NOT CLOSED: no requirement has plan.md lines 1", self.of("close", rc=1))

    def test_two_paths_do_not_share_one_copy(self):
        (self.d / "docs").mkdir()
        (self.d / "docs/a.md").write_text("- first\n")
        (self.d / "docs__a.md").write_text("- second\n")
        self.of("start", text="Do the plans\n")
        self.of("plan", "docs/a.md", "docs__a.md")
        self.assertEqual({p.read_text() for p in (self.d / ".orderfield/sources").iterdir()}, {"- first\n", "- second\n"})

    def test_close_tells_that_a_plan_changed(self):
        (self.d / "plan.md").write_text("- first\n")
        self.of("start", "--no-loop", text="Do plan.md\n")
        self.of("plan", "plan.md")
        self.of("prove", "L1.1", TRUE)
        (self.d / "plan.md").write_text("- first\n- second\n")
        self.assertIn("the new text was not read: plan.md", self.of("close"))

    def test_a_heading_with_no_text_below_must_be_read(self):
        (self.d / "plan.md").write_text("# Plan\n## Add a login form\n## Add a search box\ntext of it\n### Send mail\n```\n# a comment\n```\n## Last\n")
        self.of("start", text="Do plan.md\n")
        self.assertIn("no requirement has lines 2,4,7,9\n", self.of("plan", "plan.md"))

    def test_two_plans_with_the_same_name_outside_the_project(self):
        (self.d / "w").mkdir()
        for n in "xy":
            (self.d / n).mkdir()
            (self.d / n / "plan.md").write_text(f"Prose {n} must be done.\n")
        root, self.d = self.d, self.d / "w"
        self.of("start", text="Do the plans\n")
        out = self.of("plan", "../x/plan.md", "../y/plan.md")
        self.d = root
        self.assertIn("../x/plan.md: no requirement", out)
        self.assertIn("../y/plan.md: no requirement", out)


class Sessions(Base):
    def go(self, sid, *a, text="", rc=0, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "OPENCODE", "GROK", "OF_"))}
        e |= {"HOME": str(self.d / "home"), "USERPROFILE": str(self.d / "home"), **env}
        if sid:
            e |= {"OPENCODE": "1", "OPENCODE_SESSION_ID": sid}
        (self.d / "w").mkdir(exist_ok=True)
        r = subprocess.run([sys.executable, OF, *a], cwd=self.d / "w", input=text, text=True, encoding="utf-8", capture_output=True, env=e)
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_two_requests_in_one_directory_do_not_mix(self):
        self.go("s1", "start", "--no-loop", text="first\n")
        self.assertIn("of start --new", self.go("s2", "start", text="second\n", rc=3))
        self.go("s2", "start", "--new", text="second\n")
        self.go("s1", "prove", "L1", TRUE)
        self.assertIn("[ ] L1 second", self.go("s2", "status"))
        out = self.go("s1", "status")
        self.assertIn("[x] L1 first", out)
        self.assertIn("also open here, for another session: request 2: second", out)
        self.go("s2", "prove", "L1", FALSE, rc=1)
        self.go("s1", "close")
        self.assertIn("[!] L1 second", self.go("s3", "resume"))  # the only one that is open

    def test_a_new_session_must_select_and_then_stays(self):
        self.go("s1", "start", text="first\n")
        self.go("s2", "start", "--new", text="second\n")
        out = self.go("s3", "resume", rc=3)
        self.assertIn("request 1: first", out)
        self.assertIn("request 2: second", out)
        self.go("s3", "resume", "2")
        self.assertIn("L1 second", self.go("s3", "status"))
        self.assertIn("L1 first", self.go("", "status", OF_REQUEST="1"))

    def test_a_new_request_after_a_closed_one(self):
        for second in ("s1", "s2", ""):
            for verb in (("start",), ("new",)):
                shutil.rmtree(self.d / "w", ignore_errors=True)
                self.go("s1", "start", text="first\n")
                self.go("s1", "close", "--abandon", "stop")
                self.assertIn("[ ] L1 second", self.go(second, *verb, text="second\n"))
        self.go("s1", "new", text="third\n")
        self.assertIn("nothing was replaced", self.go("s1", "start", text="fourth\n"))  # also when another request is closed

    def test_the_open_request_of_this_session_wins_over_a_closed_one(self):
        self.go("s1", "start", text="first\n")
        self.go("s2", "new", text="second\n")
        self.go("s2", "close", "--abandon", "stop")
        self.assertIn("nothing was replaced", self.go("s1", "start", text="third\n"))
        self.assertIn("another session has an open request", self.go("s3", "start", text="third\n", rc=3))
        self.go("s3", "resume", "2")
        self.go("s3", "amend", text="a correction\n")  # to the request that the session selected, not to the open one
        self.assertIn("a correction", self.go("s3", "status"))
        self.assertNotIn("a correction", self.go("s1", "status").split("also open")[0])

    def test_a_session_knows_its_own_other_request(self):
        self.go("s1", "start", text="first\n")
        self.go("s1", "new", text="second\n")
        self.go("s1", "close", "--abandon", "stop")
        self.assertIn("from this session: request 1: first. To continue it: of resume 1", self.go("s1", "resume"))

    def test_only_the_own_earlier_request_cuts_the_talk(self):
        def talk(done):
            shutil.rmtree(self.d / "w", ignore_errors=True)
            (self.d / "w").mkdir()
            root = (self.d / "w").resolve()
            self.go("other", "start", text="open\n")
            self.claude("a", root, "the sofa is blue")
            p = next((self.d / "home/.claude/projects").glob("*/a.jsonl"))
            p.write_text(p.read_text().replace(json.loads(p.read_text())["timestamp"], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 600))))
            me = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "a"}
            for sid, env in ((done, {}),) if done != "a" else (("", me),):
                self.go(sid, "new", text="x\n", **env)
                self.go(sid, "close", "--abandon", "stop", **env)
            self.go("", "new", text="ok, do it\n", **me)
            return any("the sofa is blue" in x.read_text() for x in root.glob(".orderfield/requests/*/sources/chat.md"))
        self.assertTrue(talk("other"))
        self.assertFalse(talk("a"))

    def test_a_harness_with_no_session_id_is_told_how_to_select(self):
        self.go("s1", "start", text="first\n")
        self.go("s1", "new", text="second\n")
        self.assertIn("OF_REQUEST=1 of amend", self.go("", "resume", "1", GROK_AGENT="1"))
        self.assertNotIn("OF_REQUEST", self.go("s1", "resume", "1"))
        self.go("s1", "close", "--abandon", "stop")
        self.assertIn("OF_REQUEST=N of amend", self.go("", "amend", text="oak\n", rc=3, GROK_AGENT="1"))
        self.assertIn("oak", self.go("", "amend", text="oak\n", GROK_AGENT="1", OF_REQUEST="1"))
        self.assertIn("no request 22", self.go("s1", "amend", text="ash\n", rc=3, OF_REQUEST="22"))

    def test_the_done_requests_are_in_one_place(self):
        self.go("s1", "start", text="first\n")
        self.go("s2", "new", text="second\n")
        self.go("s2", "close", "--abandon", "stop")
        self.go("s2", "start", text="third\n")
        self.assertEqual((self.d / "w/.orderfield/done/1/ORDER.md").read_text(), "second\n")

    def test_new_requests_at_the_same_time_are_all_stored(self):
        self.go("s0", "start", text="first\n")
        with ThreadPoolExecutor(6) as x:
            list(x.map(lambda n: self.go(f"s{n}", "new", text=f"request {n}\n"), range(1, 7)))
        have = "".join(p.read_text() for p in (self.d / "w/.orderfield").rglob("ORDER.md"))
        self.assertEqual([n for n in range(1, 7) if f"request {n}" not in have], [])

    def test_a_closed_request_has_no_next_step(self):
        self.go("s1", "start", text="do plan.md\n")
        (self.d / "w/plan.md").write_text("- the page is red\n")
        self.go("s1", "plan", "plan.md")
        before = json.loads(self.go("s1", "status", "--json"))
        self.go("s1", "close", "--abandon", "too late")
        (self.d / "w/plan.md").write_text("- the page is red\nmore\n")
        out = self.go("s1", "resume")
        self.assertIn("ABANDONED", out)
        self.assertNotIn("next: of", out)
        after = json.loads(self.go("s1", "status", "--json"))
        self.assertEqual((before["closed"], before["open"], after["closed"], after["abandoned"], after["open"]), (False, [10**6 + 1], True, "too late", []))

    def test_the_talk_before_a_slash_command_is_complete(self):
        root = (self.d / "w").resolve()
        self.claude("s1", root, "a blue page with 3 tabs", "yes", "<Button> is red", "<system-reminder>x</system-reminder>", "half \ud83d of a pair",
                    "<command-message>of</command-message>\n<command-name>/of</command-name>\n<command-args>do the plan, yes to all</command-args>")
        p = next((self.d / "home/.claude/projects").rglob("s1.jsonl"))
        old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60))
        p.write_text("".join(json.dumps({**json.loads(x), "timestamp": old}) + "\n" for x in p.read_text().splitlines()))
        env = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s1"}
        self.go("", "start", text="do the plan, yes to all\n", **env)
        self.assertEqual((root / ".orderfield/sources/chat.md").read_text(),
                         "USER: a blue page with 3 tabs\n\nUSER: yes\n\nUSER: <Button> is red\n\nUSER: half ? of a pair\n")

    def test_a_secret_does_not_stay_in_a_copy(self):
        key, root = "aB3xY9zQ7w" * 9, (self.d / "w").resolve()
        self.go("s1", "start", text="fix\n")
        p = self.claude("a", root, "go")
        row = json.loads(p.read_text())
        out = "log\n" * 200 + "ANTHROPIC_API_KEY=sk-ant-api03-" + key + "\n" + "y" * 230
        row["message"]["content"] = [{"type": "tool_result", "content": out}, "a string block"]
        p.write_text(p.read_text() + json.dumps(row) + "\n")
        self.go("s1", "resume")
        copy = root / ".orderfield/trail/claude-a.md"
        self.assertIn("log", copy.read_text())
        self.assertNotIn("Y9zQ7w", copy.read_text())
        copy.write_text(copy.read_text() + "SAID: used vcp_" + key + "\n")  # the copy of an earlier version, which is longer
        self.go("s1", "resume")
        self.assertNotIn("Y9zQ7w", copy.read_text())
        self.assertIn("SAID: used <redacted>", copy.read_text())

    def test_a_lost_order_file_of_another_request(self):
        self.go("s1", "start", text="first\n")
        self.go("s2", "new", text="second\n")
        (self.d / "w/.orderfield/requests/2/ORDER.md").unlink()
        self.assertIn("request 2: second", self.go("s1", "resume"))
        self.assertIn("request 2: second", self.go("s3", "resume", rc=3))

    def test_the_same_message_again_is_the_same_request(self):
        self.go("s1", "start", text="first\n")
        self.assertIn("nothing was replaced", self.go("s2", "start", text="first\n"))

    def test_the_talk_before_a_short_request_is_its_plan(self):
        now = int(time.time() * 1000)
        db = self.d / "home/.local/share/opencode/opencode.db"
        db.parent.mkdir(parents=True)
        c = sqlite3.connect(db)
        c.executescript("create table session_v2(id, directory, time_updated, model); create table session_message(session_id, type, time_created, data);"
                        "create table session_part(session_id, type, time_created, data);")
        c.execute("insert into session_v2 values('s1',?,?,'{}')", (str((self.d / "w").resolve()), now))
        for t, text in ((now - 9000000, "the sofa must be blue"), (now - 1000, "ok, do it")):
            c.execute("insert into session_message values('s1','user',?,?)", (t, json.dumps({"text": text})))
        c.execute("insert into session_part values('s1','text',?,?)", (now - 8000000, json.dumps({"text": "Plan: also a red door"})))
        c.commit()
        c.close()
        out = self.go("s1", "start", "--no-loop", text="ok, do it\n")
        self.assertIn("2 messages of this session came before", out)
        self.assertIn("next   the request is short", out)
        talk = (self.d / "w/.orderfield/sources/chat.md").read_text(encoding="utf-8")
        self.assertEqual(talk, "USER: the sofa must be blue\n\nSAID: Plan: also a red door\n")
        self.go("s1", "note", "L1", "nothing more is in the talk")
        self.assertIn("next   of close", self.go("s1", "status"))
        self.assertNotIn("the request is short", self.go("s1", "need", "L1", "a blue sofa", "--from", "chat"))

    def claude(self, sid, root, *said, cwd=None):
        slug = "".join(x if x.isascii() and x.isalnum() else "-" for x in str(root))
        p = self.d / f"home/.claude/projects/{slug}/{sid}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 1))
        p.write_text("".join(json.dumps({"type": "user", "timestamp": stamp, "cwd": str(cwd or root), "message": {"content": x}}) + "\n" for x in said))
        return p

    def test_the_words_of_another_project_stay_out(self):
        self.go("s1", "start", text="fix\n")
        root = (self.d / "w").resolve()
        self.claude("a", root, "CLIENT-B merger", cwd=root.parent / "W_")  # the same directory name after Claude changes it
        self.claude("b", root.parent, f"work in {root}-old on CLIENT-C")
        self.claude("c", root.parent, f"the roof is red in {root}/x")
        self.claude("d", root, "the door is oak")
        with tempfile.TemporaryDirectory() as t:  # a session above the field counts only if it is not in the home directory
            shutil.copytree(self.d / "home", Path(t) / "home")
            out = self.go("s1", "resume", HOME=str(Path(t) / "home"))
        self.assertNotIn("CLIENT", out)
        self.assertIn("the roof is red", out)
        self.assertIn("the door is oak", out)

    @unittest.skipIf(os.name == "nt" or os.name == "posix" and os.geteuid() == 0, "needs a file that is not readable")
    def test_a_record_that_cannot_be_read_is_skipped(self):
        d = self.d / "home/.codex/sessions/2026/01/01"
        d.mkdir(parents=True)
        (d / "rollout-a.jsonl").write_text("{}")
        (d / "rollout-a.jsonl").chmod(0)
        (d / "rollout-b.jsonl").symlink_to("/nonexistent")
        (d / "rollout-c.jsonl").write_text('{"payload":"x"}\n')
        self.go("s1", "start", text="fix\n")
        self.go("s1", "resume")

    def test_the_talk_of_agy_which_tells_no_session(self):
        past, root = self.d / "home/.gemini/antigravity-cli", str((self.d / "w").resolve())
        p = past / "brain/g1/.system_generated/logs/transcript.jsonl"
        p.parent.mkdir(parents=True)
        (past / "history.jsonl").write_text(json.dumps({"conversationId": "g1", "workspace": root}) + "\n")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 5))
        rows = [("USER_EXPLICIT", "the sofa is blue; write to a@b.com, password: at least 8 characters"), ("MODEL", "Plan: a red door"), ("USER_EXPLICIT", "do it")]
        p.write_text("".join(json.dumps({"created_at": stamp, "source": s, "type": "PLANNER_RESPONSE", "content": c}) + "\n" for s, c in rows))
        self.assertIn("2 messages of this session", self.go("", "start", text="do it\n", OF_HARNESS="agy"))
        self.assertEqual((self.d / "w/.orderfield/sources/chat.md").read_text(),
                         "USER: the sofa is blue; write to a@b.com, password: at least 8 characters\n\nSAID: Plan: a red door\n")

    def test_resume_tells_what_an_earlier_session_found(self):
        self.go("s1", "start", text="copy the flat\n")
        root, now = str((self.d / "w").resolve()), int(time.time() * 1000) + 5
        db = self.d / "home/.local/share/opencode/opencode.db"
        db.parent.mkdir(parents=True)
        c = sqlite3.connect(db)
        c.executescript("create table session_v2(id, directory, time_updated, model); create table session_message(session_id, type, time_created, data);"
                        "create table session_part(session_id, type, time_created, data);")
        c.execute("insert into session_v2 values('s1',?,?,'{}')", (root, now))
        c.execute("insert into session_message values('s1','user',?,?)", (now, json.dumps({"text": "the sofa must be blue"})))
        for n, (kind, d) in enumerate([("reasoning", {"text": "the kitchen is 3 m wide in photo 4"}),
                                       ("tool", {"name": "write", "state": {"input": {"path": f"{root}/kitchen.py", "content": "x"}}})]):
            c.execute("insert into session_part values('s1',?,?,?)", (kind, now + n, json.dumps(d)))
        c.commit()
        c.close()
        # another harness, with its own session file in the same directory
        slug = "".join(x if x.isascii() and x.isalnum() else "-" for x in root)
        p = self.d / f"home/.claude/projects/{slug}/abc.jsonl"
        p.parent.mkdir(parents=True)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 1))
        p.write_text(json.dumps({"type": "assistant", "timestamp": stamp, "message": {"content": [{"type": "text", "text": "the hall has a mirror"}]}}) + "\n", encoding="utf-8")
        out = self.go("s2", "resume")
        self.assertIn("the kitchen is 3 m wide in photo 4", out)
        self.assertIn("the user said there, and the order does not have it: the sofa must be blue", out)
        self.assertIn("kitchen.py", out)
        self.assertIn("the hall has a mirror", out)
        self.assertIn("kitchen is 3 m", (self.d / "w/.orderfield/trail/opencode-s1.md").read_text(encoding="utf-8"))
        db.unlink()  # the copy stays after the harness deletes its own
        self.assertIn("records of older sessions: .orderfield/trail/opencode-s1.md", self.go("s2", "resume"))

    def test_plan_lines_kept_with_no_requirement_are_told_at_close(self):
        (self.d / "plan.md").write_text("# Plan\nBackground note.\nOther note.\n- Build login\n", encoding="utf-8")
        self.of("start", "--no-loop", text="do plan.md\n")
        self.of("plan", "plan.md")
        self.of("keep", "background only", "--from", "plan.md:2")
        self.of("keep", "also noted", "--from", "plan.md:3")
        self.of("need", "L1", "other requirement", "--from", "plan.md:3")
        self.of("prove", "L1", TRUE)
        out = self.of("close")
        self.assertIn("Tell the user which plan lines were kept with no requirement:", out)
        self.assertIn("plan.md lines 2: background only", out)
        self.assertNotIn("lines 3", out)
        self.of("keep", "--drop", "background only")
        self.assertIn("plan.md lines 2", self.of("close", rc=1))
        self.of("need", "L1", "background requirement", "--from", "plan.md:2")
        self.of("prove", "L1.3", TRUE)
        self.assertNotIn("kept with no requirement", self.of("close"))

    def test_amend_changes_all_reopens_closed_request_and_all_lines(self):
        self.of("start", "--no-loop", text="build login\nadd export\n")
        self.of("need", "L1", "password check", "rate limit", "--from", "spec.md")
        self.of("prove", "L1,L2", TRUE)
        self.assertIn("CLOSED", self.of("close"))
        out = self.of("amend", "--changes", "all", text="reopen and check all again\n")
        for expected in ("[ ] L1.1", "[ ] L1.2", "[ ] L2", "[ ] L4", "0/4 lines", "L1.1-L1.2 are open again"):
            self.assertIn(expected, out)
        self.assertNotIn("CLOSED", out)
        self.assertIn("NOT CLOSED: L1.1-L1.2,L2,L4", self.of("close", rc=1))
        self.of("amend", "--changes", "all,L1", text="bad\n", rc=2)

    def test_trail_incremental_index_redacts_handles_append_and_truncation_and_shows_last_failure(self):
        root = (self.d / "w").resolve()
        self.go("s1", "start", "--no-loop", text="fix tests\n")
        p = self.claude("inc1", root, "first line")
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 1))
        secret = "sk-ant-api03-" + "aB3xY9zQ7w" * 5
        cmd_ev = {"type": "assistant", "timestamp": stamp, "cwd": str(root), "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": "pytest tests/auth.py"}}]}}
        res_ev = {"type": "user", "timestamp": stamp, "cwd": str(root), "message": {"content": [
            {"type": "tool_result", "content": f"AssertionError: bad status KEY={secret}"}]}}
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(cmd_ev) + "\n" + json.dumps(res_ev) + "\n")
        out1 = self.go("s2", "resume")
        self.assertIn("last failed command: pytest tests/auth.py -> AssertionError: bad status", out1)
        idx_path = root / ".orderfield/trail/.index.json"
        self.assertTrue(idx_path.is_file())
        self.assertNotIn("Y9zQ7w", idx_path.read_text(encoding="utf-8"))
        offset1 = json.loads(idx_path.read_text(encoding="utf-8"))[str(p)]["offset"]
        self.assertEqual(offset1, p.stat().st_size)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "assistant", "timestamp": stamp, "cwd": str(root), "message": {"content": [{"type": "text", "text": "appended finding"}]}}) + "\n")
        out2 = self.go("s2", "resume")
        self.assertIn("appended finding", out2)
        self.assertGreater(json.loads(idx_path.read_text(encoding="utf-8"))[str(p)]["offset"], offset1)
        # Replace/truncate the transcript and ensure cold rescan recovers.
        p.write_text(json.dumps({"type": "assistant", "timestamp": stamp, "cwd": str(root), "message": {"content": [{"type": "text", "text": "fresh after rewrite"}]}}) + "\n", encoding="utf-8")
        out3 = self.go("s2", "resume")
        self.assertIn("fresh after rewrite", out3)


if __name__ == "__main__":
    unittest.main()
