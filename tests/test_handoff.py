"""Synthetic collection-to-editor round trip; never fetches a real book."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest import mock

from books import atomic_json
from novel_jobs import NovelJobs
from novel_worker import execute
from projects import Projects


INDEX = '<html><head><title>Harbor Letters</title></head><body><a href="/a">Chapter 1: Arrival</a><a href="/b">Chapter 2: Reply</a></body></html>'
CHAPTERS = {
    "https://fixture.example.test/index": INDEX,
    "https://fixture.example.test/a": '<html><body><article><h1>Chapter 1: Arrival</h1><p>A blue envelope reached the harbor at dawn. Synthetic handoff passage one.</p></article></body></html>',
    "https://fixture.example.test/b": '<html><body><article><h1>Chapter 2: Reply</h1><p>At dusk, a reply crossed the quiet water. Synthetic handoff passage two.</p></article></body></html>',
}


class HandoffTests(unittest.TestCase):
    def test_collector_epub_imports_reviews_and_exports_in_epub_studio(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = NovelJobs(root / "collector-jobs")
            job_id, run_id = "a" * 32, "b" * 32
            run = jobs.directory(job_id) / run_id
            run.mkdir(parents=True)
            atomic_json(run / "request.json", {"mode": "download", "url": "https://fixture.example.test/index", "title": "Harbor Letters"})

            def fake_fetch(_self, url, *_args):
                return CHAPTERS[url]

            try:
                with mock.patch("novel_worker.PublicFetcher.fetch", fake_fetch), mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
                    execute(run)
                result = json.loads((run / "result.json").read_text("utf-8"))
                job = {"id": job_id, "title": result["metadata"]["title"], "url": "https://fixture.example.test/index",
                       "requested_title": "Harbor Letters", "external": False, "revision": 1, "run": run_id,
                       "result_run": run_id, "status": "ready", "logs": [], "error": "", "exported": None,
                       "metadata": result["metadata"], "reports": result["reports"], "blockers": result["blockers"],
                       "cleanup": result["cleanup"],
                       "chapters": [{"index": i, "title": title, "path": result["paths"][i], "chars": len(body)}
                                    for i, (title, body) in enumerate(result["chapters"])]}
                jobs.save(job)
                jobs.export(job_id, 1, True)
                collected_epub, collected_name = jobs.download(job_id, "epub", 1)
                self.assertTrue(collected_epub.startswith(b"PK"))

                studio = Projects(root / "studio-projects")
                workspace = studio.create()
                pid = workspace['id']
                jobs.save(dict(job, project_id=pid))
                adopted = studio.collect(pid, workspace['revision'], jobs, job_id, 1)
                self.assertEqual(adopted['appended'], 2)
                self.assertEqual(len(adopted['tree']), 3)
                self.assertEqual(adopted['tree'][0]['title'], '书籍信息')
                self.assertEqual(adopted['tree'][0].get('role'), 'info')
                first = adopted['tree'][1]['id']
                edited = studio.edit(pid, adopted['revision'], [dict(op='paragraphs', id=first,
                                     changes=[dict(line=1, text='An edited synthetic passage.')])])
                again = studio.collect(pid, edited['revision'], jobs, job_id, 1)
                self.assertEqual(again['appended'], 0)
                self.assertEqual(again['revision'], edited['revision'])
                studio.confirm(pid, again['revision'])
                txt, _ = studio.export_text(pid, again['revision'])
                self.assertEqual(txt.count(b'An edited synthetic passage.'), 1)
                self.assertEqual(txt.count(b'Synthetic handoff passage two'), 1)
                project = studio.create("Harbor Letters")
                project = studio.upload(project["id"], collected_epub, collected_name, "template", 0, include=True)
                project = studio.confirm(project["id"], project["revision"])
                exported, name = studio.export(project["id"], project["revision"])
                self.assertTrue(name.endswith(".epub"))
                with zipfile.ZipFile(__import__("io").BytesIO(exported)) as archive:
                    self.assertIsNone(archive.testzip())
                    text = "\n".join(archive.read(p).decode("utf-8") for p in archive.namelist() if p.endswith((".xhtml", ".html")))
                self.assertIn("Synthetic handoff passage one", text)
                self.assertIn("Synthetic handoff passage two", text)
            finally:
                jobs.close()


if __name__ == "__main__":
    unittest.main()
