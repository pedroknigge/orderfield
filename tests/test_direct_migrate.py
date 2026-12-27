import json
import os
import shutil
import unittest

from tests.test_direct_core import TRUE, Base



class Migrate(Base):
    def old(self, where=".orderfield", mission="ship the report", **order):
        home = self.d / where
        (home / "waves/001/spawns").mkdir(parents=True)
        (home / "ORDER.json").write_text(json.dumps({
            "id": "ord_1", "mission": mission, "spec_closed": False,
            "constraints": ["one phase at a time", "keep a.md coverage honest", "never touch prod"], **order}))
        rows = [("total in cents", "owned"), ("old rule", "superseded"), ("header ñ", "verified_contract")]
        (home / "REQUIREMENTS.json").write_text(json.dumps({"requirements": [
            {"id": f"REQ-{n}", "text": t, "status": s, "proof_cite": "log.json" if s == "verified_contract" else None}
            for n, (t, s) in enumerate(rows, 1)]}))
        (home / "SPEC.md").write_text("the words of the user\n")
        return home

    def test_an_open_field_continues_with_its_requirements(self):
        self.old()
        self.assertIn("of start --migrate", self.of("start", text="x\n", rc=2))
        self.assertIn("2 requirements, 1 verified in 1.x, 1 open", self.of("start", "--migrate"))
        out = self.of("resume")
        self.assertIn("[ ] L1.1 total in cents", out)
        self.assertIn("[n] L1.2 header ñ", out)
        self.assertNotIn("old rule", out)
        self.assertIn("never touch prod", out)
        self.assertNotIn("coverage honest", out)
        self.assertEqual((self.d / ".orderfield/1x/SPEC.md").read_text(), "the words of the user\n")
        self.assertIn("NOT CLOSED: L1.1.", self.of("close", rc=1))
        self.of("prove", "L1.1", TRUE)
        self.assertIn("L1.2: verified in the 1.x field: log.json", self.of("close"))
        self.assertIn("no open field of version 1", self.of("start", "--migrate", rc=2))

    def test_each_open_field_becomes_a_request(self):
        self.old()
        self.old(".orderfield/fields/ord_2", "second")
        self.old(".orderfield/fields/ord_3", "closed one", spec_closed=True)
        out = self.of("start", "--migrate")
        self.assertIn("request 1:", out)
        self.assertIn("request 2:", out)
        self.assertNotIn("closed one", out)
        self.assertTrue((self.d / ".orderfield/1x/fields/ord_3/ORDER.json").is_file())

    def test_goals_notes_and_open_backlog_go_with_it(self):
        self.old(constraints=["keep the old API stable"], notes=["port 4000 is taken"], done_when=["the export opens in Excel"],
                 backlog=[{"id": "B1", "text": "dark theme", "done": False}, {"id": "B2", "text": "old wish", "done": True}])
        self.of("start", "--migrate")
        out = self.of("resume")
        for text in ("keep the old API stable", "port 4000 is taken", "the export opens in Excel", "dark theme"):
            self.assertIn(text, out)
        self.assertNotIn("old wish", out)

    def test_a_refusal_changes_nothing(self):
        home = self.old()
        spawn = home / "waves/001/spawns/kid.json"
        spawn.write_text(json.dumps({"pid": os.getpid()}))
        self.assertIn("still runs: kid", self.of("start", "--migrate", rc=2))
        spawn.unlink()
        (home / "REQUIREMENTS.json").write_text("{")
        self.assertIn("Nothing was changed", self.of("start", "--migrate", rc=2))
        self.assertTrue((home / "ORDER.json").is_file())
        self.assertFalse((self.d / ".orderfield.new").exists())

    @unittest.skipIf(os.name == "nt", "links need a privilege")
    def test_a_link_to_another_field_is_refused(self):
        home = self.old()
        real = self.d / "real.json"
        shutil.move(home / "ORDER.json", real)
        (home / "ORDER.json").symlink_to(real)
        self.assertIn("is a link", self.of("start", "--migrate", rc=2))

    def test_a_cut_between_the_renames_is_finished(self):
        self.old()
        self.of("start", "--migrate")
        os.rename(self.d / ".orderfield", self.d / ".orderfield.new")
        self.assertIn("complete now", self.of("start", "--migrate"))
        self.assertIn("L1.1 total in cents", self.of("resume"))
