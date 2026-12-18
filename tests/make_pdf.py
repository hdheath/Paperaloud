"""Build a small two-column 'journal article' PDF for tests (content is made up)."""
from __future__ import annotations

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

W, H = letter
MARGIN, GUTTER = 54, 18
COL_W = (W - 2 * MARGIN - GUTTER) / 2
BODY = ("Times-Roman", 9.5)
LEADING = 12


def _wrap(c, text, font, size, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if c.stringWidth(trial, font, size) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


class Writer:
    def __init__(self, path):
        self.c = canvas.Canvas(path, pagesize=letter)
        self.page = 1
        self.col = 0
        self.y = H - 90
        self._decorate()

    def _decorate(self):
        c = self.c
        c.setFont("Helvetica", 7.5)
        c.drawString(MARGIN, H - 36, "Journal of Test Biology 12:345 (2026)")
        c.drawRightString(W - MARGIN, 30, f"Page {self.page} of 3")

    def x(self):
        return MARGIN + self.col * (COL_W + GUTTER)

    def need(self, h):
        if self.y - h < 60:
            if self.col == 0:
                self.col = 1
                self.y = self.top
            else:
                self.c.showPage()
                self.page += 1
                self.col = 0
                self.y = H - 70
                self.top = self.y
                self._decorate()

    def heading(self, text, size=11):
        self.need(LEADING * 3)
        self.y -= 6
        self.c.setFont("Helvetica-Bold", size)
        self.c.drawString(self.x(), self.y, text)
        self.y -= LEADING + 2

    def para(self, text, font=BODY, hyphenate_at=None):
        name, size = font
        lines = _wrap(self.c, text, name, size, COL_W)
        if hyphenate_at:
            # Force a hyphenated line break inside a word, like typeset PDFs do.
            word, cut = hyphenate_at
            for i, ln in enumerate(lines[:-1]):
                if ln.endswith(word):
                    lines[i] = ln[: -len(word)] + word[:cut] + "-"
                    lines[i + 1] = word[cut:] + " " + lines[i + 1]
                    break
        for i, ln in enumerate(lines):
            self.need(LEADING)
            self.c.setFont(name, size)
            self.c.drawString(self.x() + (8 if i == 0 else 0), self.y, ln)
            self.y -= LEADING
        self.y -= 3

    def figure(self, label, caption):
        self.need(140)
        self.c.rect(self.x() + 10, self.y - 70, COL_W - 20, 70)
        for k in range(30):     # a 'plot': many small marks
            self.c.circle(self.x() + 20 + k * 7, self.y - 60 + (k * 13) % 50, 1.5)
        self.c.setFont("Helvetica", 6)
        self.c.drawString(self.x() + 14, self.y - 10, "Relative TE")
        self.y -= 82
        lines = _wrap(self.c, f"{label}. {caption}", "Helvetica", 7.5, COL_W)
        for i, ln in enumerate(lines):
            self.c.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 7.5)
            self.c.drawString(self.x(), self.y, ln)
            self.y -= 9.5
        self.y -= 8

    def save(self):
        self.c.save()


FILLER = ("Polysome profiling separates messenger RNAs by the number of bound ribosomes, and "
          "long-read sequencing of each fraction identifies the full-length isoform. ")


def build(path):
    w = Writer(path)
    c = w.c
    c.setFont("Helvetica-Bold", 18)
    c.drawString(MARGIN, H - 80, "Isoform-specific translation in a test cell line")
    c.setFont("Helvetica", 10)
    c.drawString(MARGIN, H - 98, "Harrison Heath, Jane Doe")
    abstract = ("Abstract. Alternative untranslated regions change how messenger RNAs are translated. "
                "We measured ribosome association for twelve thousand isoforms and found that isoforms "
                "with longer 3′ UTRs were less associated with heavy polysomes (Smith et al., 2020). "
                + FILLER * 2)
    y = H - 125
    for ln in _wrap(c, abstract, "Times-Roman", 10, W - 2 * MARGIN):
        c.setFont("Times-Roman", 10)
        c.drawString(MARGIN, y, ln)
        y -= 13
    w.y = w.top = y - 20

    w.heading("Introduction")
    w.para("Messenger RNA isoforms differ in their ends and in the regulatory elements they carry "
           "[1, 2]. " + FILLER * 3, hyphenate_at=("translation", 5))
    w.para("COLUMN-ONE-MARKER. " + FILLER * 4 + "This sentence ends the first column text.")
    w.heading("Results")
    w.heading("Long reads resolve isoforms", size=9.5)
    w.para("COLUMN-TWO-MARKER. Isoforms with longer 3′ UTRs were less polysome associated "
           "(Figure 1A; Jones and Lee, 2019). " + FILLER * 5)
    w.figure("Figure 1", "Polysome association by isoform. (A) Fraction of reads in heavy polysomes. "
             "(B) Example gene. Error bars show the standard deviation of three replicates.")
    w.para(FILLER * 6)
    w.heading("Discussion")
    w.para("These results suggest that the 3′ UTR tunes translation in this system [3]. " + FILLER * 4)
    w.heading("References")
    for i in range(1, 6):
        w.para(f"{i}. Author A, Author B. A paper about translation. J Test Biol. 20{10 + i};{i}:1-10.",
               font=("Times-Roman", 8))
    w.save()


if __name__ == "__main__":
    import sys
    build(sys.argv[1] if len(sys.argv) > 1 else "sample.pdf")
