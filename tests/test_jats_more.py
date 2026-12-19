"""JATS features seen in eLife, Nature-family and PMC author manuscripts (content invented)."""
from paperaloud.jats import parse_jats
from paperaloud.render import RenderOptions, build_script, to_text

XML = """<?xml version="1.0"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink">
 <front>
  <journal-meta><journal-title-group><journal-title>Journal of Tests</journal-title></journal-title-group></journal-meta>
  <article-meta>
   <article-id pub-id-type="doi">10.9999/test.0001</article-id>
   <title-group><article-title>A made-up study of reporter cultures</article-title></title-group>
   <contrib-group><contrib contrib-type="author"><name><surname>Example</surname><given-names>Ada</given-names></name></contrib></contrib-group>
   <pub-date><year>2026</year></pub-date>
   <abstract><p>The ordinary abstract of the invented study, in one sentence.</p></abstract>
   <abstract abstract-type="executive-summary"><title>eLife digest</title>
     <p>Cells make proteins from messages. This invented digest explains the study for anyone.</p></abstract>
  </article-meta>
 </front>
 <body>
  <p>An opening paragraph with no section around it, as in a short letter <xref ref-type="bibr" rid="r1">1</xref>.</p>
  <sec sec-type="results"><title>Signal rises with dose</title>
   <p>The signal rose with dose (<xref ref-type="fig" rid="f1">Figure 1</xref>).</p>
   <boxed-text><caption><title>Box 1. What a reporter is</title></caption>
     <p>A reporter is a gene whose product is easy to measure.</p></boxed-text>
   <fig id="f1"><label>Figure 1.</label><caption><title>Dose response.</title><p>(A) Design.</p></caption></fig>
   <fig id="f1s1"><label>Figure 1&#x2014;figure supplement 1.</label><caption><title>More doses.</title></caption></fig>
  </sec>
  <sec sec-type="materials|methods"><title>Procedures</title><p>Cultures were grown for two days.</p></sec>
 </body>
 <floats-group>
  <fig id="e1"><label>Extended Data Fig. 1</label><caption><p>An extra figure kept apart.</p></caption></fig>
  <fig id="s3"><label>Supplementary Figure 3</label><caption><p>Another extra figure.</p></caption></fig>
 </floats-group>
</article>
"""


def test_jats_digest_boxes_types_and_labels():
    p = parse_jats(XML)
    assert [s.kind for s in p.sections] == ["digest", "introduction", "results", "methods"]
    assert p.sections[0].title == "eLife digest" and "for anyone" in p.sections[0].paragraphs[0]
    assert p.sections[1].title == "Introduction"                 # loose opening paragraphs
    assert p.sections[2].kind == "results"                       # from sec-type, not the title
    assert [s.title for s in p.sections[2].subsections] == ["Box 1. What a reporter is"]
    assert p.sections[3].kind == "methods"
    labels = [f.label for f in p.figures]
    assert labels == ["Figure 1", "Figure 1 supplement 1", "Extended Data Figure 1", "Figure S3"]
    assert [f.supplementary for f in p.figures] == [False, True, True, True]


def test_jats_listening_order():
    text = to_text(build_script(parse_jats(XML), RenderOptions()))
    assert text.index("eLife digest") < text.index("An opening paragraph")
    assert "A reporter is a gene" in text and "Figure 1. Dose response" in text
    assert "More doses" not in text and "extra figure" not in text       # supplements are skipped
    assert "Cultures were grown" not in text                              # methods are skipped
