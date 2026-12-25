# mmf/streamlit_mermaid.py
from __future__ import annotations

import html

import streamlit.components.v1 as components


def render_mermaid(mermaid_code: str, *, height: int = 760) -> None:
    """
    Render Mermaid as an actual diagram (not a code block).

    - Deterministic
    - No external Python deps
    - Uses Mermaid via CDN
    """
    code = html.escape(mermaid_code)

    # The diagram lives in its own frame, so it loads the page's typeface itself.
    # Mermaid sizes each box from its text, so it waits for that typeface.
    html_payload = f"""
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400..700&display=swap">
    <div class="mmf-mermaid">
      <pre class="mermaid">{code}</pre>
    </div>

    <script type="module">
      import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.esm.min.mjs";
      mermaid.initialize({{
        startOnLoad: false,
        theme: "base",
        fontFamily: '"Hanken Grotesk", "Helvetica Neue", Arial, sans-serif',
        themeVariables: {{
          background: "#f1f2f2",
          primaryColor: "#f1f2f2",
          primaryTextColor: "#15171a",
          primaryBorderColor: "#15171a",
          lineColor: "#5b6068",
          clusterBkg: "#f1f2f2",
          clusterBorder: "#c6c9cc",
          edgeLabelBackground: "#f1f2f2"
        }},
        securityLevel: "loose",
        flowchart: {{
          curve: "basis",
          htmlLabels: true
        }}
      }});
      await document.fonts.load('16px "Hanken Grotesk"').catch(() => null);
      await mermaid.run();
    </script>
    """

    components.html(html_payload, height=height, scrolling=True)
