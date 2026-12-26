"""The app should open on a scored sample pack, not an empty page."""

from __future__ import annotations

from pathlib import Path

import pytest
import streamlit
import yaml
from streamlit.testing.v1 import AppTest

from mmf import sidebar

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class _Upload:
    """The part of an uploaded file the compare view reads."""

    def __init__(self, name: str, content: bytes) -> None:
        self.name = name
        self._content = content

    def getvalue(self) -> bytes:
        return self._content


def _compare(monkeypatch: pytest.MonkeyPatch, *uploads: _Upload) -> AppTest:
    """Open the compare view as if these files had been uploaded."""
    real = streamlit.file_uploader

    def fake(label: str, *args: object, **kwargs: object) -> object:
        if label == "Upload vertical packs":
            return list(uploads)
        return real(label, *args, **kwargs)

    monkeypatch.setattr(streamlit, "file_uploader", fake)
    app = AppTest.from_file(APP_PATH, default_timeout=120).run()
    app.radio[0].set_value("Compare verticals").run()
    assert not app.exception
    return app


def _sample_upload(name: str) -> _Upload:
    return _Upload(name, (EXAMPLES / name).read_bytes())


def _page_text(app: AppTest) -> str:
    """Return the rendered markdown and HTML of the page as one string."""
    return " ".join(block.value for block in app.markdown)


class TestDefaultSample:
    """Which bundled pack is shown before anything is uploaded."""

    def test_default_sample_is_a_pack_with_gaps(self):
        """The default should be the pack that gives the review something to find."""
        examples = sidebar.load_sidebar_examples()
        index = sidebar.default_sample_index(examples)

        assert examples[index].file_name == sidebar.DEFAULT_SAMPLE_FILE

    def test_default_falls_back_to_the_first_pack(self):
        """A repo without the default pack should still open on a sample."""
        other = sidebar.SidebarExample("Other", "other.yaml", b"pack: other", "")

        assert sidebar.default_sample_index([other]) == 0

    def test_no_examples_means_no_sample(self):
        """With nothing bundled, the picker offers nothing and the empty page stays."""
        assert sidebar.render_sample_picker([]) is None


class TestAppOpensOnASample:
    """End-to-end: first load and switching sample."""

    def test_first_load_shows_a_scored_pack(self):
        """A first-time visitor sees a readiness band and decisions without uploading."""
        app = AppTest.from_file(APP_PATH, default_timeout=120).run()

        assert not app.exception
        assert app.selectbox(key="sample_pack").value == "Search decision gap"
        assert any("Showing the bundled sample" in note.value for note in app.caption)
        text = _page_text(app)
        assert "Fragile" in text
        assert 'headline">0 of 2 decisions ready</h1>' in text

    def test_switching_sample_rescores_the_page(self):
        """Picking the healthy pack changes the verdict on the same page."""
        app = AppTest.from_file(APP_PATH, default_timeout=120).run()
        app.selectbox(key="sample_pack").set_value("Onboarding (healthy)").run()

        assert not app.exception
        text = _page_text(app)
        assert 'headline">2 of 2 decisions ready</h1>' in text
        assert "0 of 2 decisions ready" not in text

    def test_compare_view_leads_with_the_count_across_verticals(self):
        """The comparison opens on its own verdict, not on a page title."""
        app = AppTest.from_file(APP_PATH, default_timeout=120).run()
        app.radio[0].set_value("Compare verticals").run()

        assert not app.exception
        assert "10 of 14 decisions ready</h1>" in _page_text(app)


class TestCompareUploads:
    """Uploaded packs are compared on their own."""

    def test_uploads_count_only_their_own_decisions(self, monkeypatch):
        app = _compare(
            monkeypatch,
            _sample_upload("search_decision_gap.yaml"),
            _sample_upload("onboarding_measurement_ready.yaml"),
        )

        assert not app.checkbox[0].value
        assert "2 of 4 decisions ready</h1>" in _page_text(app)

    def test_the_same_content_is_skipped_and_said(self, monkeypatch):
        app = _compare(
            monkeypatch,
            _sample_upload("search_decision_gap.yaml"),
            _sample_upload("onboarding_measurement_ready.yaml"),
        )
        app.checkbox[0].check().run()

        assert "10 of 14 decisions ready</h1>" in _page_text(app)
        skipped = [w.value for w in app.warning if "same content" in w.value]
        assert len(skipped) == 2

    def test_two_packs_with_one_name_show_their_files(self, monkeypatch):
        first = yaml.safe_load(
            (EXAMPLES / "search_decision_gap.yaml").read_text(encoding="utf-8")
        )
        second = {**first, "decisions": first["decisions"][:1]}
        app = _compare(
            monkeypatch,
            _Upload("a.yaml", yaml.safe_dump(first).encode("utf-8")),
            _Upload("b.yaml", yaml.safe_dump(second).encode("utf-8")),
        )

        text = _page_text(app)
        assert "Search &amp; Discovery (a.yaml)" in text
        assert "Search &amp; Discovery (b.yaml)" in text


class TestPageNotes:
    """Small statements on the review page."""

    def test_no_warnings_means_no_mention_of_them(self):
        app = AppTest.from_file(APP_PATH, default_timeout=120).run()
        app.selectbox(key="sample_pack").set_value("Onboarding (healthy)").run()

        assert [note.value for note in app.success if "structural" in note.value] == [
            "No structural errors."
        ]

    def test_the_quick_check_scores_the_ticked_boxes(self):
        app = AppTest.from_file(APP_PATH, default_timeout=120).run()
        assert "**Nothing ticked yet: 6 gaps.**" in _page_text(app)

        for key in ("owner", "query", "tests", "tracking", "guardrail", "review"):
            app.checkbox(key=f"quick_{key}").check()
        app.run()

        assert not app.exception
        assert "**Ready, if your answers are right.**" in _page_text(app)
        assert any(
            note.value.startswith("Based only on your answers.") for note in app.caption
        )
