"""Report options: how a document is shown (its theme, contents, numbering, and page), kept apart
from what it says. Options are read from code or from one flat ``report.toml``; they are never
part of a document's data, so JSON does not change with them.

Importing this module never fails and needs only numpy's package, through `quant_toolbox.data`.
"""

from __future__ import annotations

import base64
import dataclasses
import re
from dataclasses import dataclass
from pathlib import Path

from quant_toolbox.data import ConfigError, load_config

# Ten colours, each at least 3:1 against white (WCAG non-text contrast), none near black.
COLOURS = (
    "#2563eb",
    "#dc2626",
    "#16a34a",
    "#9333ea",
    "#ea580c",
    "#0891b2",
    "#db2777",
    "#a16207",
    "#4f46e5",
    "#64748b",
)
DEFAULT_ACCENT = "#2563eb"
DEFAULT_FONT = "system-ui, sans-serif"
LAYOUTS = ("report", "slides")
MARKDOWN_CHARTS = ("none", "files")
FLAVOURS = ("markdown", "quarto")
PAGES = ("a4", "letter")
_HEX = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
_FONT_FORBIDDEN = ("<", ">", "{", "}", ";")
_LOGO_TYPES = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


@dataclass(frozen=True)
class ReportOptions:
    """How a report is shown. Pass it as ``options=`` to `render_html`, `render_markdown`,
    `write_report`, `render_pdf`, or `write_pdf`, or read it from a flat TOML file with `load`.

    Where each option applies (``yes``: it is used; ``no``: the format ignores it, as documented
    here, and the document is otherwise the same):

    ============================ ========= ============ ======== ========= ============ ========
    Option                       HTML      HTML         Slides   PDF       Markdown     Excel,
                                 (pygal)   (plotly)                       (.md)        JSON
    ============================ ========= ============ ======== ========= ============ ========
    ``colours``, ``accent``      yes       yes          yes      yes       chart files  no
    ``font``                     yes       yes          yes      no (core) chart files  no
    ``logo``, ``css``            yes       yes          yes      logo only no           no
    ``toc``, ``numbered``        yes       yes          numbered PDF toc   yes          no
                                                        only     (no links)
    ``page``                     no        no           no       yes       no           no
    ============================ ========= ============ ======== ========= ============ ========

    ``layout="slides"`` makes a deck: a title slide, then one slide per block, in HTML, PDF, and
    ``.qmd`` (a reveal.js deck through Quarto), and in a ``.md`` only with ``flavour="quarto"``.
    `write_report` refuses it for any other ``.md``, and for ``.json`` and ``.xlsx``. Slides are
    16:9, so ``page`` does not apply to them. The existing ``charts=`` argument of `render_html` and
    `write_report` chooses how HTML draws charts; it is not an option. ``markdown_charts="files"``
    writes each chart as an SVG file beside a ``.md`` and links it (it needs the ``charts`` extra).
    ``flavour="quarto"`` writes Quarto Markdown, which is what a ``.qmd`` is: the same text with
    YAML front matter, callouts, columns, tab sets, and numbered cross-references. Its charts are
    always files beside it, and a theme that differs from the default is written as ``_brand.yml``
    inside that folder, named by the front matter's ``brand``. The firm runs ``quarto render``
    itself.

    ``toc=True`` always shows a contents list. Without it, an HTML page of more than six blocks
    gets one, as before. ``numbered`` labels tables "Table 1." and charts "Figure 1." in
    HTML, Markdown, and PDF; tile tables are headline numbers and are not numbered.
    ``accent`` colours the information callout's border in HTML, and the title in PDF. ``css`` is
    appended last to the HTML page's stylesheet.
    """

    layout: str = "report"  # "report", or "slides": a deck (HTML, PDF, and .qmd)
    markdown_charts: str = "none"  # ".md" only: "none", or "files" (R3)
    toc: bool = False  # a contents list (HTML, PDF, Markdown)
    numbered: bool = False  # "Table 3", "Figure 2" in HTML, Markdown, and PDF
    flavour: str = "markdown"  # ".md" output: "markdown", or "quarto" (R3)
    page: str = "a4"  # PDF: "a4" or "letter"; slides are always 16:9
    slide_rows: int = 12  # slides: a longer table continues on the next slide
    colours: tuple[str, ...] = COLOURS  # series colours, in order
    accent: str = DEFAULT_ACCENT  # a hex colour, as above
    font: str = DEFAULT_FONT  # CSS and chart font family (not PDF's core font)
    logo: str = ""  # an image file (svg, png, jpg, gif, webp); embedded as a data URI
    css: str = ""  # extra CSS for the HTML page, appended last

    def __post_init__(self) -> None:
        _one_of("layout", self.layout, LAYOUTS)
        _one_of("markdown_charts", self.markdown_charts, MARKDOWN_CHARTS)
        _one_of("flavour", self.flavour, FLAVOURS)
        _one_of("page", self.page, PAGES)
        if (
            isinstance(self.slide_rows, bool)
            or not isinstance(self.slide_rows, int)
            or self.slide_rows < 1
        ):
            raise ValueError(
                f"slide_rows must be a whole number of at least 1, not {self.slide_rows!r}."
            )
        if not self.colours:
            raise ValueError("colours must list at least one hex colour, such as '#0b3d91'.")
        for colour in (*self.colours, self.accent):
            if not _HEX.fullmatch(colour):
                raise ValueError(f"A colour is a hex code such as '#0b3d91', not {colour!r}.")
        if not self.font.strip() or any(mark in self.font for mark in _FONT_FORBIDDEN):
            raise ValueError(f"font must be a CSS font family, not {self.font!r}.")
        if "</" in self.css:
            raise ValueError("css must not contain '</': it would end the page's style element.")

    @classmethod
    def load(cls, path: str | Path) -> ReportOptions:
        """Read the options from a flat TOML file. A relative ``logo`` is resolved against the
        file's folder. A missing logo, an unknown key, or a wrong type is a `ValueError` that names
        the problem."""
        source = Path(path)
        options = load_config(source, cls, error=ConfigError)
        if options.logo:
            logo = Path(options.logo)
            if not logo.is_absolute():
                logo = source.parent / logo
            options = dataclasses.replace(options, logo=str(logo))
            logo_data_uri(options.logo)  # refused now, not when the first report is drawn
        return options


def logo_data_uri(logo: str) -> str:
    """The logo file as a ``data:`` URI, for embedding. A missing file, or a type that is not an
    image, is a `ValueError` naming the path."""
    path = Path(logo)
    kind = _LOGO_TYPES.get(path.suffix.lower())
    if kind is None:
        raise ValueError(f"The logo '{logo}' must be an image: one of {', '.join(_LOGO_TYPES)}.")
    if not path.is_file():
        # Quoted, not repr: a Windows path keeps single backslashes, as the operator wrote it.
        raise ValueError(f"The logo '{logo}' is not a file; check the path in report.toml.")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{kind};base64,{encoded}"


def _one_of(name: str, value: str, allowed: tuple[str, ...]) -> None:
    if value not in allowed:
        raise ValueError(f"Unknown {name} {value!r}; use one of {', '.join(allowed)}.")
