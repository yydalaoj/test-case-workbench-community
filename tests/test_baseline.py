import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))
import baseline as b
import report as rep
import archive
sys.path.pop(0)


class BaselineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        self.refs = root / "answers.json"
        b.write(self.refs, {"upload": {"risks":["check"]}})
        self.src = root / "01"
        self.src.mkdir()
        self.pack = root / "pack"
        b.write(self.src/"result.json", {"testCases":[dict(
            id="TC-001",sourceRefs=["/Users/test/a"],title="导出", steps=[dict(action="读",expected="正确")])]})
        h = b.sha(b.body("upload").encode())
        b.write(root/"manifest.json", dict(judge=b.sha(self.refs.read_bytes()),samples={"upload":{"input":h}}))
        b.write(self.src/"record.json",dict(index=1, input=h, sample="upload", arm="A", repeat=1, calls=[],
                status="generated", count=1, seconds=10, resultHash=b.sha((self.src/"result.json").read_bytes())))
        self.rows = rep.ledger(root)

    def test_balanced(self):
        self.assertEqual(len(set(b.schedule())), 30)
        for name in b.SAMPLES:
            for arm in "AB":
                self.assertEqual([n for k,a,n in b.schedule() if (k,a)==(name,arm)], [1,2,3])

    def test_stops(self):
        self.assertTrue(b.blocked([dict(status="failed",halt=True)]))
        self.assertTrue(b.blocked([dict(status="running")]))
        self.assertTrue(b.blocked([dict(status="failed")]*2))
        self.assertFalse(b.blocked([dict(status="failed"),dict(status="clarification")]))
        self.assertTrue(b.STOP.search("You've hit your usage limit"))

    def test_mismatch(self):
        b.write(self.refs,{})
        with self.assertRaises(ValueError):
            rep.packet(self.root,self.rows,self.pack,self.refs)
        b.write(self.src/"result.json",{})
        with self.assertRaises(ValueError):
            rep.ledger(self.root)

    def test_blinding_and_dispute(self):
        rep.packet(self.root,self.rows,self.pack,self.refs)
        self.assertEqual(len(b.read(self.pack/"private-key.json")),2)
        for i in (1,2):
            folder = self.pack/f"R{i}"
            doc = next(folder.glob("*.md")).read_text()
            for term in ("TC-001","sourceRefs","/Users/","model","runId"):
                self.assertNotIn(term,doc)
            path = folder/"scores.json"
            scores = b.read(path)
            s = next(iter(scores.values()))
            s.update(gate="pass",risks=[i-1],unsupported=0,duplicates=0,executable=1,
                     evidence="C1",dimensions=dict.fromkeys(rep.DIMS,3))
            b.write(path,scores)
        self.assertEqual(rep.reconcile(self.rows,self.pack),{})
        self.assertIn("1",b.read(self.pack/"differences.json"))
        b.write(self.pack/"resolved.json",{"1":s})
        self.assertEqual(rep.reconcile(self.rows,self.pack)[1]["risks"],[1])

    def test_unknown_not_success(self):
        self.assertIn("待评",rep.report(self.rows,{}))
        self.assertEqual(rep.stats([]),"—")
        with self.assertRaises(ValueError):
            rep.validate(dict(sample="upload",risks=[1],gate="pass",evidence=""),self.rows[0],1)

    def test_archive_excludes_raw_logs_and_rechecks_results(self):
        dest = self.root / "local"
        (dest / "裁判").mkdir(parents=True)
        (dest / "裁判/判据.json").write_bytes(self.refs.read_bytes())
        (self.root / "lock").touch()
        (self.src / "direct.jsonl").write_text("not for sharing")
        self.assertFalse(archive.collect(self.root, dest))
        self.assertTrue((dest / "盲评-01/R1/scores.json").exists())
        self.assertFalse((dest / "记录/01/direct.jsonl").exists())
        self.assertEqual(rep.ledger(dest / "记录"), self.rows)
        b.write(dest / "记录/01/result.json", {})
        with self.assertRaises(ValueError):
            archive.collect(self.root, dest)
