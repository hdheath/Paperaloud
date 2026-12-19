"""Saved article web pages as input. The page below is invented."""
from paperaloud import load
from paperaloud.render import RenderOptions, build_script, to_text

PAGE = """<!DOCTYPE html>
<html><head>
<title>A small study of made-up things | Journal of Examples</title>
<meta name="citation_title" content="A small study of made-up things">
<meta name="citation_author" content="Rivera, Ana">
<meta name="citation_author" content="Okafor, Ben">
<meta name="citation_journal_title" content="Journal of Examples">
<meta name="citation_doi" content="10.1234/example.2024.001">
<meta name="citation_publication_date" content="2024/03/05">
</head><body>
<nav><a href="/">Home</a> <a href="/issues">Issues</a> Subscribe to our newsletter today</nav>
<article>
<h1>A small study of made-up things<span class="footnote">Thanks: equal contribution.</span></h1>
<section class="abstract"><h2>Abstract</h2>
<p>We measured a number of invented quantities and report that they behave as expected in all the conditions tested here.</p></section>
<h2>Introduction</h2>
<p>Invented quantities have been studied for many years <a href="#bib1" class="citation">[1]</a>, and several groups have
described their behaviour in detail<sup><a href="#bib2">2</a></sup>. Here we revisit the question with a new method.</p>
<aside class="related-articles"><p>Related article: something else entirely that should never be read aloud.</p></aside>
<h2>Results</h2>
<h3>The first measurement works</h3>
<p>The first measurement gave a clear answer across every replicate that we ran in the laboratory.</p>
<figure class="figure"><span>Download: Download high-res image (2MB)</span><img src="f1.jpg">
<span class="captions"><span><p>Figure 1. The first measurement. (A) A drawing of the set-up used. (B) Values for each replicate.</p></span></span></figure>
<h3>The second measurement agrees</h3>
<p>The second measurement agreed with the first in all but one of the replicates examined.</p>
<figure><img src="f2.jpg"><figcaption>Fig. 2: The second measurement. Points show replicates and bars show the mean.</figcaption></figure>
<h2>Discussion</h2>
<p>Together the two measurements suggest that invented quantities are stable under the conditions used.</p>
<h2>References</h2>
<ol><li>Someone A. A paper about invented things. J Ex. 2001.</li><li>Other B. Another paper. J Ex. 2005.</li></ol>
</article>
<footer><p>Copyright notice and cookie settings that should be ignored by the reader.</p></footer>
</body></html>"""


def _page(tmp_path):
    f = tmp_path / "saved.html"
    f.write_text(PAGE, encoding="utf-8")
    return load(str(f))


def test_html_structure(tmp_path):
    p = _page(tmp_path)
    assert p.source_format == "html"
    assert p.title == "A small study of made-up things"
    assert p.authors == ["Ana Rivera", "Ben Okafor"]
    assert p.doi == "10.1234/example.2024.001" and p.journal == "Journal of Examples" and str(p.year) == "2024"
    assert p.abstract.startswith("We measured")
    kinds = [s.kind for s in p.sections]
    assert kinds[:3] == ["introduction", "results", "discussion"]
    results = p.sections[1]
    assert [s.title for s in results.subsections] == ["The first measurement works", "The second measurement agrees"]


def test_html_figures_and_junk(tmp_path):
    p = _page(tmp_path)
    assert [f.label for f in p.figures] == ["Figure 1", "Figure 2"]
    assert p.figures[0].caption.startswith("The first measurement") and "Download" not in p.figures[0].caption
    full = RenderOptions(skip=("references",))
    text = to_text(build_script(p, full), full)
    assert "Figure 1" in text and "second measurement agreed" in text
    for junk in ("newsletter", "Related article", "cookie", "Thanks", "Download", "[1]", "Someone A"):
        assert junk not in text, junk
    assert "in detail." in text.replace("detail .", "detail.")
