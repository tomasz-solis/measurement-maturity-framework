"""The app should open on a scored sample pack, not an empty page."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from mmf import sidebar

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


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
