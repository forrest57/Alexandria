"""Tests for the scripts that guard the wiki: merge, staging check, lint, copy check, ingest and scoring.

Each test copies tools/ into a temporary folder, because the scripts find the project from their own location. No test
calls a model or the network.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
SID = "doe-clear-writing-2020"
PAGE = "A good label tells the reader what a switch will do before anyone has to press it."


class Project:
    def __init__(self, root):
        self.root = root
        shutil.copytree(REPO / "tools", root / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        self.write("wiki/registry.yaml", "# header\n\n{}\n")
        self.write("wiki/log.md", "# Log\n")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read(self, name):
        return (self.root / name).read_text(encoding="utf-8")

    def registry(self):
        return yaml.safe_load(self.read("wiki/registry.yaml"))

    def run(self, tool, *args):
        p = subprocess.run([sys.executable, "-X", "utf8", str(self.root / "tools" / tool), *args], cwd=self.root,
                           capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60)
        return p.returncode, p.stdout + p.stderr


def concept(cid, prose="Labels tell readers what to expect (p. 1).", aliases="[]", edges=""):
    return (f"---\nid: {cid}\ntype: concept\ntitle: {cid}\naliases: {aliases}\nsummary: A summary.\n"
            f"sources: [{SID}]\n---\n{prose}\n\n## Edges\n{edges}\n")


def claim(cid="doe-labels-set-expectations", prose="Readers predict a result from its label (p. 1).", target="clear-label",
          evidence=f"{SID} p.1", rel="supports"):
    return (f"---\nid: {cid}\ntype: claim\ntitle: Labels set expectations\nstance_of: {SID}\nsources: [{SID}]\n---\n"
            f"{prose}\n\n## Edges\n- {rel} [[{target}]] — {evidence}\n")


@pytest.fixture
def project(tmp_path):
    """One source with two body chunks, not studied yet."""
    p = Project(tmp_path)
    p.write(f"wiki/sources/{SID}.md",
            f"---\nid: {SID}\ntype: source\ntitle: Clear Writing\nkind: book\nauthor: Jane Doe\nyear: 2020\n"
            f"license: test\nraw_path: raw/{SID}/\noriginal_filename: x.pdf\n---\nA test source.\n")
    p.write(f"raw/{SID}/pages/0001.txt", f"[pdf 1 | p. 1]\n{PAGE}\n")
    p.write(f"raw/{SID}/chunks.yaml", yaml.safe_dump({"parts": [
        {"id": "ch01", "kind": "body", "title": "One", "pdf": [1, 1]},
        {"id": "ch02", "kind": "body", "title": "Two", "pdf": [1, 1]}]}))
    return p


def stage(project, ch01, ch02=None):
    project.write(f"staging/{SID}/ch01.md", ch01)
    project.write(f"staging/{SID}/ch02.md", ch02 or claim("doe-second", "A second point (p. 1)."))


def merge(project, decisions):
    project.write(f"staging/{SID}/decisions.yaml", yaml.safe_dump(decisions))
    return project.run("merge_staging.py", SID, "--apply")


# ---------- merge ----------

def test_report_lists_proposals_without_touching_the_wiki(project):
    stage(project, concept("clear-label") + "=====\n" + claim())
    code, out = project.run("merge_staging.py", SID)
    assert code == 0 and "1 proposed concepts" in out
    assert yaml.safe_load(project.read(f"staging/{SID}/decisions.yaml")) == {"clear-label": "accept"}
    assert not (project.root / "wiki/concepts").exists()


def test_accept_creates_node_registry_entry_and_clean_lint(project):
    stage(project, concept("clear-label") + "=====\n" + claim())
    code, out = merge(project, {"clear-label": "accept"})
    assert code == 0, out
    assert project.registry()["clear-label"]["summary"] == "A summary."
    assert f"study {SID}" in project.read("wiki/log.md")
    code, out = project.run("check_wiki.py")
    assert code == 0, out


def test_merge_decision_adds_alias_and_retargets_edges(project):
    stage(project, concept("clear-label"),
          concept("label-promise", "A second phrasing (p. 1).") + "=====\n" + claim(target="label-promise"))
    code, out = merge(project, {"clear-label": "accept", "label-promise": "merge clear-label"})
    assert code == 0, out
    assert list(project.registry()) == ["clear-label"]
    assert "label promise" in project.registry()["clear-label"]["aliases"]
    assert "[[clear-label]]" in project.read("wiki/claims/doe-labels-set-expectations.md")
    assert not (project.root / "wiki/concepts/label-promise.md").exists()


def test_refine_decision_adds_edge_with_evidence(project):
    stage(project, concept("clear-label"), concept("warning-label", "Warning labels mean danger (p. 1)."))
    merge(project, {"clear-label": "accept", "warning-label": "refine clear-label"})
    assert f"- refines [[clear-label]] — {SID} p.1" in project.read("wiki/concepts/warning-label.md")


@pytest.mark.parametrize("bad", [{"evidence": ""}, {"target": "no-such-node"}])
def test_merge_drops_edges_without_evidence_or_target(project, bad):
    stage(project, concept("clear-label") + "=====\n" + claim(**bad))
    code, out = merge(project, {"clear-label": "accept"})
    assert code == 0 and "dropped: {'" in out
    assert "## Edges" not in project.read("wiki/claims/doe-labels-set-expectations.md")


def test_reread_round_extends_an_existing_node(project):
    stage(project, concept("clear-label") + "=====\n" + claim())
    merge(project, {"clear-label": "accept"})
    project.write(f"staging/{SID}/r1/ch01.md", claim(prose="It fails when labels all look alike (p. 1)."))
    code, out = project.run("merge_staging.py", SID, "--round", "r1", "--apply")
    assert code == 0, out
    text = project.read("wiki/claims/doe-labels-set-expectations.md")
    assert "Readers predict" in text and "It fails when" in text
    assert text.count("- supports") == 1


# ---------- staging check ----------

@pytest.mark.parametrize("block, problem", [
    (claim(prose=PAGE + " (p. 1)."), "copied run"),
    (claim(prose="No reference here."), "no page ref"),
    (claim(evidence="somewhere"), "bad evidence"),
    (claim(rel="proves"), "unknown relation"),
    (claim(target="no-such-node"), "unknown target"),
])
def test_staging_check_reports(project, block, problem):
    stage(project, concept("clear-label") + "=====\n" + block)
    code, out = project.run("check_staging.py", SID)
    assert code == 1 and problem in out, out


def test_staging_check_quotes_yaml_values(project):
    stage(project, concept("clear-label") + "=====\n" + claim().replace("title: Labels", "title: Labels: they"))
    code, out = project.run("check_staging.py", SID)
    assert code == 0, out
    assert 'title: "Labels: they set expectations"' in project.read(f"staging/{SID}/ch01.md")


# ---------- lint and copy check ----------

@pytest.mark.parametrize("old, new, problem", [
    (f" — {SID} p.1", "", "edge without valid evidence"),
    ("supports", "proves", "unknown rel"),
    ("[[clear-label]]", "[[gone]]", "missing node"),
    ("Readers predict a result from its label", PAGE, "copied from"),
    ("id: doe-labels", "id: other-labels", "does not match file name"),
    ("(p. 1)", "", "no page reference"),
])
def test_lint_fails_on(project, old, new, problem):
    stage(project, concept("clear-label") + "=====\n" + claim())
    merge(project, {"clear-label": "accept"})
    node = "wiki/claims/doe-labels-set-expectations.md"
    assert old in project.read(node)
    project.write(node, project.read(node).replace(old, new))
    code, out = project.run("check_wiki.py", "--quiet")
    assert code == 1 and problem in out, out


def test_lint_fails_on_duplicate_alias(project):
    stage(project, concept("clear-label", aliases="[label text]"), concept("warning-label", aliases="[label text]"))
    merge(project, {"clear-label": "accept", "warning-label": "accept"})
    code, out = project.run("check_wiki.py", "--quiet")
    assert code == 1 and "alias 'label text' used 2 times" in out


def test_lint_warns_when_raw_text_is_missing(project):
    stage(project, concept("clear-label") + "=====\n" + claim())
    merge(project, {"clear-label": "accept"})
    shutil.rmtree(project.root / "raw")
    code, out = project.run("check_wiki.py")
    assert code == 0 and "copy check skipped" in out


def test_check_copy_uses_exit_code(project):
    project.write("report.md", f"As the book says, {PAGE}")
    project.write("clean.md", "Labels should differ when the switches do different things.")
    assert project.run("check_copy.py", SID, "report.md")[0] == 1
    assert project.run("check_copy.py", SID, "clean.md")[0] == 0


# ---------- scoring and ingest ----------

def test_audit_score(project):
    points = [{"status": s} for s in ("covered", "covered", "partial", "missing")]
    project.write(f"exams/{SID}/ch01/audit-r0.yaml", yaml.safe_dump({"points": points}))
    code, out = project.run("exam_score.py", SID)
    assert code == 0 and "62%" in out and "BELOW" in out


def write_book(path):
    """A title page numbered i, then three chapters numbered from 1, so printed pages differ from PDF indexes."""
    doc = pymupdf.open()
    titles = ["Title Page", "1 Labels", "2 Switches", "3 Warnings"]
    for title in titles:
        doc.new_page().insert_text((72, 72), f"{title}\n{PAGE}\n{PAGE}\n{PAGE}")
    doc.set_toc([[1, title, n] for n, title in enumerate(titles, 1)])
    doc.set_page_labels([{"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
                         {"startpage": 1, "prefix": "", "style": "D", "firstpagenum": 1}])
    doc.save(path)


def test_ingest_pdf(tmp_path):
    p = Project(tmp_path)
    pdf = tmp_path / "book.pdf"
    write_book(pdf)
    code, out = p.run("ingest_pdf.py", str(pdf), "--id", SID, "--title", "Notes", "--author", "A", "--year", "2026")
    assert code == 0, out
    assert pdf.exists()  # ingest copies the file, never moves it
    parts = yaml.safe_load(p.read(f"raw/{SID}/chunks.yaml"))["parts"]
    assert [x["kind"] for x in parts] == ["front", "body", "body", "body"]
    assert p.read(f"raw/{SID}/pages/0003.txt").startswith("[pdf 3 | p. 2]")
    assert p.run("check_wiki.py")[0] == 0


def test_tools_accept_an_empty_wiki(tmp_path):
    p = Project(tmp_path)
    assert p.run("check_wiki.py")[0] == 0
    code, out = p.run("wiki_search.py", "anything")
    assert code == 1 and "no notes yet" in out
