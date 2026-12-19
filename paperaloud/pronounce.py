"""Turn reading text into text a voice can say properly.

A text-to-speech voice reads what it is given. "miRNA" comes out as "mirna", "eIF4E" as a
stumble, "RNA-seq" as "R N A sek", and "AUG" as the month. This module rewrites such terms
into something every voice gets right ("micro RNA", "E-I-F-4-E", "RNA seek", "A-U-G")
just before the audio is made. The .listen.txt you read stays as the paper wrote it.

Three layers, applied in this order:

1. your own list (``--pronounce FILE``, or ``~/.paperaloud/pronounce.txt`` if it exists);
2. a built-in list for molecular biology and genomics (LEXICON below);
3. general rules: gene symbols without vowels are spelled out, short nucleotide motifs are
   spelled, long sequences are replaced by their length.

A list file has one entry per line, ``term = how to say it``. Lines starting with ``#`` are
comments. A term is matched as a whole word and with the capitals as written, so
``TOP = top`` does not touch "top". Write ``term =`` with nothing after it to protect a term
from the built-in list and the rules.

``hard_words(text)`` lists the terms in a paper that no layer covers and that a voice will
probably get wrong, most frequent first: the candidates for your list.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path

# Spelled letters are joined with hyphens ("A-U-G"): voices read that as letter names, where
# "A U G" risks the article "a" and "A.U.G." is heard as three sentences.

LEXICON: dict[str, str] = {
    # --- kinds of RNA and DNA
    "mRNA": "messenger RNA", "mRNAs": "messenger RNAs",
    "pre-mRNA": "pre-messenger RNA", "pre-mRNAs": "pre-messenger RNAs",
    "miRNA": "micro RNA", "miRNAs": "micro RNAs", "microRNA": "micro RNA", "microRNAs": "micro RNAs",
    "lncRNA": "long non-coding RNA", "lncRNAs": "long non-coding RNAs",
    "lincRNA": "long intergenic non-coding RNA", "lincRNAs": "long intergenic non-coding RNAs",
    "ncRNA": "non-coding RNA", "ncRNAs": "non-coding RNAs",
    "siRNA": "small interfering RNA", "siRNAs": "small interfering RNAs",
    "shRNA": "short hairpin RNA", "shRNAs": "short hairpin RNAs",
    "sgRNA": "single guide RNA", "sgRNAs": "single guide RNAs",
    "gRNA": "guide RNA", "gRNAs": "guide RNAs",
    "tRNA": "transfer RNA", "tRNAs": "transfer RNAs",
    "rRNA": "ribosomal RNA", "rRNAs": "ribosomal RNAs",
    "snRNA": "small nuclear RNA", "snRNAs": "small nuclear RNAs",
    "snoRNA": "small nucleolar RNA", "snoRNAs": "small nucleolar RNAs",
    "piRNA": "piwi-interacting RNA", "piRNAs": "piwi-interacting RNAs",
    "circRNA": "circular RNA", "circRNAs": "circular RNAs",
    "eRNA": "enhancer RNA", "eRNAs": "enhancer RNAs",
    "dsRNA": "double-stranded RNA", "ssRNA": "single-stranded RNA",
    "dsDNA": "double-stranded DNA", "ssDNA": "single-stranded DNA",
    "cDNA": "C-DNA", "cDNAs": "C-DNAs", "gDNA": "genomic DNA", "mtDNA": "mitochondrial DNA",
    "RNP": "R-N-P", "RNPs": "R-N-Ps", "mRNP": "messenger R-N-P", "mRNPs": "messenger R-N-Ps",
    "snRNP": "snurp", "snRNPs": "snurps", "hnRNP": "H-N-R-N-P", "hnRNPs": "H-N-R-N-Ps",
    # --- transcript features
    "uORF": "upstream ORF", "uORFs": "upstream ORFs", "dORF": "downstream ORF", "dORFs": "downstream ORFs",
    "smORF": "small ORF", "smORFs": "small ORFs", "sORF": "short ORF", "sORFs": "short ORFs",
    "uAUG": "upstream A-U-G", "uAUGs": "upstream A-U-Gs",
    "UTR": "U-T-R", "UTRs": "U-T-Rs", "CDS": "C-D-S", "TSS": "T-S-S", "TSSs": "T-S-Ss",
    "TES": "T-E-S", "PAS": "P-A-S", "IRES": "eye-rez", "IRESs": "eye-rezes",
    "poly(A)": "poly-A", "Poly(A)": "Poly-A", "polyA": "poly-A", "poly(U)": "poly-U",
    "poly(A)+": "poly-A plus", "poly(A)-": "poly-A minus",
    "m6A": "M-6-A", "m7G": "M-7-G", "m5C": "M-5-C", "m1A": "M-1-A",
    "NMD": "N-M-D", "APA": "A-P-A", "RBP": "R-B-P", "RBPs": "R-B-Ps",
    "PTC": "P-T-C", "PTCs": "P-T-Cs", "EJC": "E-J-C", "snRNA-seq": "single-nucleus RNA seek",
    # --- methods
    "RNA-seq": "RNA seek", "RNA-Seq": "RNA seek", "RNAseq": "RNA seek",
    "scRNA-seq": "single-cell RNA seek", "scRNA-Seq": "single-cell RNA seek",
    "lrRNA-seq": "long-read RNA seek", "LR-seq": "long-read seek", "srRNA-seq": "short-read RNA seek",
    "DNA-seq": "DNA seek", "ChIP-seq": "chip seek", "ChIP-Seq": "chip seek", "ChIP": "chip",
    "ATAC-seq": "attack seek", "CLIP-seq": "clip seek", "iCLIP": "eye-clip", "eCLIP": "E-clip",
    "PAR-CLIP": "par clip", "HITS-CLIP": "hits clip", "Ribo-seq": "ribo seek", "Ribo-Seq": "ribo seek",
    "CAGE": "cage", "Iso-Seq": "eye-so seek", "IsoSeq": "eye-so seek", "PRO-seq": "pro seek",
    "GRO-seq": "grow seek", "Hi-C": "high C", "CUT&RUN": "cut and run", "CUT&Tag": "cut and tag",
    "qPCR": "quantitative PCR", "RT-qPCR": "R-T quantitative PCR", "qRT-PCR": "quantitative R-T PCR",
    "RT-PCR": "R-T PCR", "ddPCR": "digital droplet PCR", "RACE": "race",
    "SDS-PAGE": "S-D-S page", "PAGE": "page", "FACS": "fax", "ELISA": "eliza", "FISH": "fish",
    "smFISH": "single-molecule fish", "CRISPR": "crisper", "CRISPRi": "crisper I", "CRISPRa": "crisper A",
    "Cas9": "cass 9", "dCas9": "dead cass 9", "Cas13": "cass 13", "TALEN": "tay-len", "TALENs": "tay-lens",
    "SILAC": "sigh-lack", "LC-MS/MS": "L-C tandem mass spec", "MS/MS": "tandem mass spec",
    "PacBio": "pack bio", "ONT": "O-N-T", "MPRA": "M-P-R-A", "MPRAs": "M-P-R-As",
    "UMI": "U-M-I", "UMIs": "U-M-Is", "UMAP": "you-map", "t-SNE": "tee-snee", "tSNE": "tee-snee",
    "PCA": "P-C-A", "GSEA": "G-S-E-A", "GO": "G-O", "FDR": "F-D-R", "TPM": "T-P-M", "FPKM": "F-P-K-M",
    "RPKM": "R-P-K-M", "CPM": "C-P-M", "AUC": "A-U-C", "ROC": "R-O-C", "SNP": "snip", "SNPs": "snips",
    "SNV": "S-N-V", "SNVs": "S-N-Vs", "indel": "in-del", "indels": "in-dels", "eQTL": "E-Q-T-L",
    "eQTLs": "E-Q-T-Ls", "sQTL": "S-Q-T-L", "sQTLs": "S-Q-T-Ls", "GWAS": "gee-wass",
    # --- databases and tools
    "GENCODE": "gen-code", "Ensembl": "ensemble", "RefSeq": "ref seek", "UniProt": "uni-prot",
    "GTEx": "G-tex", "TCGA": "T-C-G-A", "ENCODE": "en-code", "FANTOM": "phantom", "FANTOM5": "phantom 5",
    "GEO": "G-E-O", "SRA": "S-R-A", "UCSC": "U-C-S-C", "NCBI": "N-C-B-I", "BLAST": "blast",
    "DESeq2": "D-E-seek 2", "edgeR": "edge R", "STAR": "star", "minimap2": "mini-map 2",
    "SQANTI": "squanty", "SQANTI3": "squanty 3", "IsoQuant": "eye-so quant", "StringTie": "string tie",
    "StringTie2": "string tie 2", "samtools": "sam tools", "bedtools": "bed tools", "Seurat": "sue-rah",
    "LRGASP": "L-R-gasp", "GFF": "G-F-F", "GTF": "G-T-F", "FASTQ": "fast Q", "FASTA": "fast A",
    "BAM": "bam", "SAM": "sam", "VCF": "V-C-F",
    # --- cells, proteins, pathways
    "HEK293": "heck 2 9 3", "HEK293T": "heck 2 9 3 T", "HEK": "heck", "HeLa": "hee-la",
    "A549": "A 5 4 9", "K562": "K 5 62", "U2OS": "U-2-O-S", "HepG2": "hep G 2", "MCF7": "M-C-F 7",
    "MCF-7": "M-C-F 7", "iPSC": "I-P-S-C", "iPSCs": "I-P-S-Cs", "hESC": "human E-S-C",
    "hESCs": "human E-S-Cs", "mESC": "mouse E-S-C", "mESCs": "mouse E-S-Cs", "MEF": "meff", "MEFs": "meffs",
    "mTOR": "em-tor", "mTORC1": "em-tor C 1", "mTORC2": "em-tor C 2",
    "eIF4F": "E-I-F-4-F", "4E-BP": "4-E-B-P", "4E-BP1": "4-E-B-P-1", "4E-BPs": "4-E-B-Ps",
    "PABP": "pab-P", "PABPC1": "pab-P-C-1", "Pol II": "pol 2", "RNAPII": "RNA pol 2",
    "RNAP II": "RNA pol 2", "Pol III": "pol 3", "Pol I": "pol 1", "TOP": "top",
    "CPSF": "C-P-S-F", "CstF": "C-S-T-F", "SR": "S-R", "U2AF": "U-2-A-F", "UPF1": "upf 1",
    "XRN1": "X-R-N-1", "XRN2": "X-R-N-2", "DCP2": "D-C-P-2", "CCR4-NOT": "C-C-R-4 not",
    "AGO2": "argonaute 2", "AGO": "argonaute", "DICER": "dicer", "RISC": "risk",
    "KRAS": "K-ras", "NRAS": "N-ras", "HRAS": "H-ras", "BRCA1": "bracka 1", "BRCA2": "bracka 2",
    "EGFR": "E-G-F-R", "TP53": "T-P-53", "p53": "P-53", "MYC": "mick", "c-Myc": "see-mick", "c-MYC": "see-mick",
    "NF-κB": "N-F kappa B", "NF-kB": "N-F kappa B", "TGF-β": "T-G-F beta", "IFN-γ": "interferon gamma",
    "ATP": "A-T-P", "GTP": "G-T-P", "NAD+": "N-A-D plus", "NADH": "N-A-D-H",
    # --- units and shorthand that a voice trips on
    "kDa": "kilodaltons", "Da": "daltons", "rpm": "R-P-M", "nt": "nucleotides", "nts": "nucleotides",
    "bp": "base pairs", "kb": "kilobases", "Mb": "megabases", "Gb": "gigabases", "aa": "amino acids",
    "wt": "wild type", "WT": "wild type", "KO": "knockout", "KD": "knockdown", "OE": "overexpression",
    "w/v": "weight per volume", "v/v": "volume per volume", "w/o": "without",
    "et al": "and colleagues",
    # --- more shorthand met in the test library
    "miR": "micro RNA", "miRs": "micro RNAs", "miR-": "micro RNA ", "lrRNA": "long-read RNA", "srRNA": "short-read RNA", "dRNA": "direct RNA",
    "scRNA": "single-cell RNA", "snRNA-Seq": "single-nucleus RNA seek", "scATAC": "single-cell attack",
    "scATAC-seq": "single-cell attack seek", "PolyA": "Poly-A", "RNase": "R-N-ace", "RNases": "R-N-aces",
    "DNase": "D-N-ace", "RNAi": "RNA-I", "CpG": "C-P-G", "CpGs": "C-P-Gs", "GFP": "G-F-P", "eGFP": "E-G-F-P",
    "EGFP": "E-G-F-P", "YFP": "Y-F-P", "eYFP": "E-Y-F-P", "RFP": "R-F-P", "mCherry": "em-cherry",
    "tdTomato": "T-D tomato", "LoF": "loss of function", "GoF": "gain of function", "oORF": "overlapping ORF",
    "oORFs": "overlapping ORFs", "HuR": "hue R", "HER2": "her 2", "PI3K": "P-I-3 kinase", "GRCh38": "G-R-C-H 38",
    "GRCh37": "G-R-C-H 37", "hg38": "H-G 38", "hg19": "H-G 19", "mm10": "M-M 10", "mm39": "M-M 39",
    "MinION": "min-ion", "PromethION": "promethion", "GridION": "grid-ion", "XGBoost": "X-G boost",
    "SciPy": "sigh pie", "NumPy": "num pie", "IgG": "I-G-G", "IgM": "I-G-M", "IgA": "I-G-A", "EdU": "E-D-U",
    "BrdU": "B-R-D-U", "4sU": "4-S-U", "qRT": "quantitative R-T", "LNCaP": "link cap", "PCa": "prostate cancer",
    "U2AF1": "U-2-A-F-1", "U2AF2": "U-2-A-F-2", "SF3B1": "S-F-3-B-1", "AUGs": "A-U-Gs", "TIS": "T-I-S",
    "TISs": "T-I-Ss", "ASO": "A-S-O", "ASOs": "A-S-Os", "3'UTR": "3-prime U-T-R", "5'UTR": "5-prime U-T-R",
}

# Run before the lists, which would otherwise read the unit on its own ("220-nt" -> "220-nucleotides").
_FIRST: list[tuple[re.Pattern, object]] = [
    # miR-21, miR-200c, let-7a
    (re.compile(r"\bmiR-(\d+)([a-z]?)\b"), lambda m: f"micro RNA {m.group(1)}" + (f" {m.group(2).upper()}" if m.group(2) else "")),
    (re.compile(r"\blet-7([a-z]?)\b"), lambda m: "let 7" + (f" {m.group(1).upper()}" if m.group(1) else "")),
    (re.compile(r"\b(\d+)-(nt|bp|kb|aa)\b"),
     lambda m: f"{m.group(1)}-" + {"nt": "nucleotide", "bp": "base-pair", "kb": "kilobase", "aa": "amino-acid"}[m.group(2)]),
]

_RULES: list[tuple[re.Pattern, object]] = [
    # eIF4E, eIF2α, eEF1A: initiation and elongation factors
    (re.compile(r"\be(IF|EF|RF)(\d)([A-Za-zα-ω]?)(\d?)(s?)\b"),
     lambda m: "E-" + "-".join(m.group(1)) + "-" + m.group(2)
     + (" " + _GREEK.get(m.group(3), m.group(3)) if m.group(3) in _GREEK else
        ("-" + m.group(3).upper() if m.group(3) else "")) + ("-" + m.group(4) if m.group(4) else "") + m.group(5)),
    (re.compile(r"\be(IF|EF|RF)s\b"), lambda m: "E-" + "-".join(m.group(1)) + "s"),
    # H3K27ac, H3K4me3
    (re.compile(r"\bH([234][AB]?)K(\d+)(ac|me\d?|ub)\b"),
     lambda m: f"H-{m.group(1)} K-{m.group(2)} " + {"ac": "acetylation", "ub": "ubiquitination"}.get(
         m.group(3), {"me": "methylation", "me1": "mono-methylation", "me2": "di-methylation",
                      "me3": "tri-methylation"}.get(m.group(3), m.group(3)))),
    # anything-seq not in the list: "TT-seq", "3P-seq"
    (re.compile(r"(?<=[A-Za-z0-9])-[Ss]eq\b"), " seek"),
    # genotype marks
    (re.compile(r"(?<=\w)\s?[\u2212-]/[\u2212-](?=[\s.,;)]|$)"), " null"),
    (re.compile(r"(?<=\w)\s?\+/[\u2212-](?=[\s.,;)]|$)"), " heterozygous"),
    (re.compile(r"(?<=\w)\s?\+/\+(?=[\s.,;)]|$)"), " wild type"),
    # units after a number
    (re.compile(r"(?<=\d)\s?(?:x|\u00d7)\s?g\b"), " times g"),
    (re.compile(r"(?<=\d)\s?kDa\b"), " kilodaltons"),
    (re.compile(r"(?<=\d)\s?aa\b"), " amino acids"),
    (re.compile(r"(?<=\d)\s?h\b(?!-)"), " hours"),
    (re.compile(r"(?<=\d)\s?min\b"), " minutes"),
    (re.compile(r"(?<=\d)\s?wk\b"), " weeks"),
    (re.compile(r"(?<=\d)\s?Mb\b"), " megabases"),
    (re.compile(r"(?<=\d)\s?Gb\b"), " gigabases"),
    # symbols
    (re.compile(r"\s?\u2212\s?(?=\d)"), " minus "),
    (re.compile(r"(?<=[A-Za-z])\u2019s\b"), "'s"),
    (re.compile(r"\s&\s"), " and "),
    (re.compile(r"\s=\s"), " equals "),
]

_GREEK = {"α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon", "ζ": "zeta", "η": "eta",
          "θ": "theta", "κ": "kappa", "λ": "lambda", "μ": "mu", "π": "pi", "ρ": "rho", "σ": "sigma",
          "τ": "tau", "φ": "phi", "χ": "chi", "ψ": "psi", "ω": "omega", "Δ": "delta", "Σ": "sigma", "Ψ": "psi"}

# Acronyms every voice already spells or says correctly: leave them alone.
_FINE = set("""RNA RNAs DNA DNAs PCR ORF ORFs USA UK EU NIH FDA WHO AIDS HIV COVID SARS MERS NASA
    PDF HTML URL API CPU GPU RAM AI ML NLP LASER RADAR OK ID IDs II III IV VI VII VIII IX XI XII
    AND OR NOT THE FOR IN OF TO A AN AS AT BY IS IT ON""".split())

# Letter runs in a gene symbol that people say as a word; everything else is spelled.
_SAYABLE = set("FOX HIF WEE IMP RAS RAF MYC JUN FOS SOX PAX HOX MEK ERK JAK STAT SMAD NOTCH CAS TET DICER "
               "UPF PUM CELF ELAV NOVA MAX MAD BAX BAD BID BIM BAK KIT MET RET ROS ALK ABL SRC YES FYN LYN "
               "TOR RAG REV TAT GAG POL ENV NEF VIF HEK HELA COS CHO VERO".split())
_MUTATION = re.compile(r"\b([ACDEFGHIKLMNPQRSTVWY])(\d{2,4})([ACDEFGHIKLMNPQRSTVWY*])\b")
_SYMBOL = re.compile(r"\b(?=[A-Za-z0-9]*\d)(?=[A-Z])[A-Z][A-Za-z]{1,6}\d{1,4}[A-Za-z]?\d?\b")
_SHORT_PLURAL = re.compile(r"\b([A-Z]{2,4})s\b")
_NUC = re.compile(r"\b[ACGUT]{3,}\b")
_RNA_ONLY = re.compile(r"U")
_CODON_CONTEXT = re.compile(r"\b(?:codons?|start|stop|motifs?|sequences?|hexamers?|sites?|triplets?|repeats?|box)\b", re.I)
_ENGLISH_NUC = {"CAT", "TAG", "TAT", "ACT", "GAG", "GAT", "TAC", "CAG", "ATTAC", "TATA", "CAGE", "GAGA", "CCAAT", "GATA"}
_GENE = re.compile(r"\b([A-Z][A-Z0-9]{2,9})(s?)\b")
_HARD = re.compile(r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*(?:[a-z]|\d))[A-Za-z][A-Za-z0-9]{2,14}(?![A-Za-z0-9])")


def _spell(tok: str) -> str:
    """'MKRN1' -> 'M-K-R-N-1', 'RBM10' -> 'R-B-M-10' (numbers of two digits and more stay whole)."""
    parts = re.findall(r"[A-Za-z]|\d+", tok)
    return "-".join(p.upper() if p.isalpha() else p for p in parts)


def load_list(path: str | os.PathLike | None = None) -> dict[str, str]:
    """Read a ``term = spoken`` file. With no path, ~/.paperaloud/pronounce.txt if it exists."""
    if path is None:
        default = Path(os.environ.get("PAPERALOUD_PRONOUNCE", Path.home() / ".paperaloud" / "pronounce.txt"))
        if not default.exists():
            return {}
        path = default
    out: dict[str, str] = {}
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"{path}, line {n}: expected 'term = how to say it', got {line!r}")
        term, spoken = line.split("=", 1)
        if term.strip():
            out[term.strip()] = spoken.strip()
    return out


def _compile(terms) -> re.Pattern | None:
    terms = sorted(terms, key=len, reverse=True)
    if not terms:
        return None
    # A "word" here may hold ( ) + / - and may sit next to punctuation; it may not touch a letter or digit.
    return re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(re.escape(t) for t in terms) + r")(?![A-Za-z0-9])")


def spoken(text: str, user: dict[str, str] | None = None, builtin: bool = True,
           abbreviations: dict[str, str] | None = None) -> str:
    """Rewrite ``text`` so that a text-to-speech voice pronounces its technical terms.

    ``abbreviations`` are the ones the paper defines (see find_abbreviations): an acronym the
    paper introduces is spelled out letter by letter unless a list says how to say it.
    """
    user = user or {}
    table = {}
    for a in (abbreviations or {}):
        if a.isupper() and a.isalpha() and 2 <= len(a) <= 6 and a not in _FINE:
            table[a] = "-".join(a)
            table[a + "s"] = "-".join(a) + "s"
    if builtin:
        table.update(LEXICON)
    table.update(user)
    keep = {t for t, s in table.items() if not s}           # "term =" protects a term
    table = {t: s for t, s in table.items() if s}
    holds: list[str] = []

    def hold(s: str) -> str:
        holds.append(s)
        return f"\x00{len(holds) - 1}\x00"

    if builtin:
        for pat, r in _FIRST:
            text = pat.sub(lambda m, r=r: hold(r(m)), text)
    # 1 and 2: the lists. Replacements are parked so that later rules cannot touch them.
    for pat, source in ((_compile(keep), None), (_compile(table), table)):
        if pat is not None:
            text = pat.sub(lambda m: hold(source[m.group(0)] if source else m.group(0)), text)
    if not builtin:
        return re.sub(r"\x00(\d+)\x00", lambda m: holds[int(m.group(1))], text)

    # 3: rules
    for pat, rep in _RULES:
        text = pat.sub(lambda m, rep=rep: hold(rep(m) if callable(rep) else m.expand(rep)), text)

    def nuc(m: re.Match) -> str:
        s = m.group(0)
        if len(s) > 12:
            return hold(f"a sequence of {len(s)} nucleotides")
        near = text[max(0, m.start() - 40):m.end() + 40]
        if _RNA_ONLY.search(s) or len(s) >= 5 and s not in _ENGLISH_NUC or \
                (s not in _ENGLISH_NUC and _CODON_CONTEXT.search(near)):
            return hold("-".join(s))
        return s
    text = _NUC.sub(nuc, text)

    def gene(m: re.Match) -> str:
        s = m.group(1)
        letters = re.sub(r"\d", "", s)
        if s in _FINE or len(letters) < 2:
            return m.group(0)
        if not re.search(r"[AEIOU]", letters):
            return hold(_spell(s) + m.group(2))   # no vowel to say it with: "MKRN1", "RBM10", "LCLs"
        return m.group(0)
    text = _GENE.sub(gene, text)

    # K700E, V354E: an amino-acid change
    text = _MUTATION.sub(lambda m: hold(f"{m.group(1)}-{m.group(2)}-{'stop' if m.group(3) == '*' else m.group(3)}"), text)

    def symbol(m: re.Match) -> str:
        """Gene and cell-line symbols with a number: 'ATF4' -> 'A-T-F-4', 'WEE1' -> 'WEE 1', 'Rbm10' -> 'R-B-M-10'."""
        s = m.group(0)
        if s in _FINE:
            return s
        out = []
        for part in re.findall(r"[A-Za-z]+|\d+", s):
            if part.isdigit():
                out.append(part)
            elif part.upper() in _SAYABLE or (part[1:].islower() and len(part) > 2 and re.search(r"[aeiou]", part)):
                out.append(part)                       # "WEE", "Ago", "Xrn"? (no vowel -> spelled)
            else:
                out.append("-".join(part.upper()))
        return hold(" ".join(out).replace(" ", "-") if all(len(p) <= 2 or "-" in p or p.isdigit() for p in out)
                    else " ".join(out))
    text = _SYMBOL.sub(symbol, text)
    # TFs, TEs, SJs: short plural acronyms, where a voice may try a word ("tees")
    text = _SHORT_PLURAL.sub(lambda m: m.group(0) if m.group(1) in _FINE or m.group(0) in ("ORFs",)
                             else hold("-".join(m.group(1)) + "s"), text)

    for g, name in _GREEK.items():
        text = re.sub(rf"(?<=\w){re.escape(g)}|{re.escape(g)}(?=\w)", f" {name} ", text).replace(g, name)
    text = re.sub(r"\x00(\d+)\x00", lambda m: holds[int(m.group(1))], text)
    return re.sub(r"[ \t]{2,}", " ", text)


# --- the paper's own abbreviations ---------------------------------------------------------

_SHORT = re.compile(r"\(([A-Za-z0-9][A-Za-z0-9\-/′']{1,11})\)")
_ABBR_ENTRY = re.compile(r"([A-Za-z0-9][A-Za-z0-9\-/′']{1,11})\s*[:,\u2013\u2014=]\s*([^;.]{3,90})(?:[;.]|$)")
_STOP = {"a", "an", "the", "of", "and", "in", "for", "to", "by", "on", "with", "or"}


def _long_form(short: str, before: str) -> str | None:
    """The words in front of "(SHORT)" that it stands for, after Schwartz and Hearst (2003):
    walk both strings from the right; each character of the short form has to be found, in order,
    in the long form, and the first one has to start a word."""
    letters = [c for c in short if c.isalnum()]
    words = before.split()
    words = words[-min(len(letters) + 5, 2 * len(letters)):]
    cand = " ".join(words)
    s_i, l_i = len(short) - 1, len(cand) - 1
    while s_i >= 0:
        c = short[s_i].lower()
        if not c.isalnum():
            s_i -= 1
            continue
        while l_i >= 0 and (cand[l_i].lower() != c or (s_i == 0 and l_i > 0 and cand[l_i - 1].isalnum())):
            l_i -= 1
        if l_i < 0:
            return None
        s_i -= 1
        l_i -= 1
    long = cand[l_i + 1:].strip(" ,;:-")
    n = len(long.split())
    if not long or n > 2 * len(letters) or n > len(letters) + 5 or len(long) <= len(short) \
            or long.split()[0].lower() in _STOP or short.lower() in long.lower().split():
        return None
    return long


def find_abbreviations(paragraphs, abbreviation_text: str = "") -> dict[str, str]:
    """What the paper itself says its abbreviations mean: {"NMD": "nonsense-mediated decay"}.

    Two sources: definitions in running text, "nonsense-mediated decay (NMD)", and an
    Abbreviations section or footnote, "NMD, nonsense-mediated decay; UTR, untranslated region".
    """
    found: dict[str, str] = {}
    for m in _ABBR_ENTRY.finditer(abbreviation_text or ""):
        short, long = m.group(1), m.group(2).strip()
        if any(c.isupper() for c in short) and " " not in short and len(long) > len(short):
            found.setdefault(short, long)
    for p in paragraphs:
        for m in _SHORT.finditer(p):
            short = m.group(1)
            single = short[:-1] if short.endswith("s") and len(short) > 3 and not short[:-1].endswith("s") \
                and any(c.isupper() for c in short[:-1]) else short
            if sum(c.isupper() for c in single) < 1 or single.isdigit() or len(single) < 2 \
                    or re.fullmatch(r"[A-Z]?[a-z]+", single) or re.fullmatch(r"[A-H]|[ivxIVX]+", single):
                continue
            long = _long_form(single, p[max(0, m.start() - 200):m.start()])
            if long:
                long = long.strip(" \u2019\u201d'\"")
                if short != single and long.endswith("s"):
                    long = long[:-1]                    # "open reading frames (ORFs)" defines ORF
                if "," not in long and "\u00d7" not in long:
                    found.setdefault(single, long)
    return found


def paper_abbreviations(paper) -> dict[str, str]:
    """find_abbreviations for a parsed paper: running text, legends, and any Abbreviations section."""
    paras = [paper.abstract or ""]
    listed = []
    for s in paper.sections:
        for sec in s.walk():
            if sec.title.lower().strip(" .:").startswith("abbreviation"):
                listed += sec.paragraphs
            elif s.kind != "references":
                paras += sec.paragraphs
    for p in paras:                                      # "Abbreviations: NMD, nonsense-mediated decay; ..."
        m = re.search(r"\bAbbreviations?(?: used)?\s*:\s*(.+)", p)
        if m:
            listed.append(m.group(1))
    paras += [f.caption for f in paper.figures]
    return find_abbreviations(paras, " ; ".join(listed))


def expand_abbreviations(text: str, abbr: dict[str, str], mode: str = "first") -> str:
    """Say an abbreviation in full where a listener needs it.

    A reader can glance back to where "NPC" was defined; a listener cannot. With mode "first"
    (the default) the full form is spoken the first time the abbreviation comes up in each
    section, and the short form after that. "all" always speaks the full form; "none" never.
    Where the paper defines it, "nonsense-mediated decay (NMD)" becomes "nonsense-mediated
    decay, or NMD,". Sections are the "Section: ..." lines of the listening text.
    """
    # Terms every reader in the field knows are not spelled out again: only the paper's own.
    abbr = {a: l for a, l in (abbr or {}).items() if a not in LEXICON and a not in _FINE and a + "s" not in LEXICON}
    if not abbr or mode == "none":
        return text
    whole_paper: set[str] = set()
    pat = re.compile(r"(?<![A-Za-z0-9\-])(" + "|".join(re.escape(a) for a in sorted(abbr, key=len, reverse=True))
                     + r")(s?)(?![A-Za-z0-9])")
    out = []
    for part in re.split(r"(?m)^(?=Section: )", text):
        seen: set[str] = whole_paper if mode == "once" else set()

        def sub(m: re.Match) -> str:
            a, plural = m.group(1), m.group(2)
            long = abbr[a]
            before = part[max(0, m.start() - len(long) - 12):m.start()]
            defined_here = long.lower().rstrip("s") in before.lower() and before.rstrip().endswith("(")
            if defined_here:
                seen.add(a)
                return m.group(0)                      # tidied to ", or NMD," below
            if mode != "all" and a not in seen and \
                    long.lower().rstrip("s") in part[max(0, m.start() - 160):m.start()].lower():
                seen.add(a)                            # the full form was said a moment ago
                return m.group(0)
            if mode == "all" or a not in seen:
                seen.add(a)
                full = long + ("s" if plural and not long.endswith("s") else "")
                if re.search(r"(?:^|[.!?:]\s|\n)$", part[max(0, m.start() - 2):m.start()]):
                    full = full[:1].upper() + full[1:]          # starts a sentence
                elif full.split()[0].istitle() and len(full.split()) > 1 and not full.split()[1][:1].isupper():
                    full = full[:1].lower() + full[1:]          # "Alternative splicing" mid-sentence
                return full if mode == "all" else f"{full} ({a}{plural})"
            return m.group(0)
        part = pat.sub(sub, part)
        out.append(part)
    text = "".join(out)
    # "long form (ABBR)" reads better aloud as "long form, or ABBR,"
    text = re.sub(r"\s\(((?:" + "|".join(re.escape(a) for a in sorted(abbr, key=len, reverse=True))
                  + r")s?)\)(\s?[,.;:])?", lambda m: f", or {m.group(1)}" + (m.group(2) or ","), text)
    return text


def hard_words(text: str, user: dict[str, str] | None = None, limit: int = 60,
               abbreviations: dict[str, str] | None = None) -> list[tuple[str, int, str]]:
    """Terms no layer covers that a voice will probably get wrong: (term, count, what it would be read as).

    These are words that mix capitals with lower case or digits ("HuR", "Xrn1", "nanoCAGE") and
    are left unchanged by ``spoken``. Add the ones you care about to your list.
    """
    user = user or {}
    seen: Counter = Counter()
    for m in _HARD.finditer(text):
        tok = m.group(0)
        if len(tok) < 3 or tok in _FINE or tok in user or tok in LEXICON:
            continue
        if tok.endswith("s") and (tok[:-1] in LEXICON or tok[:-1] in user or tok[:-1] in _FINE):
            continue
        if re.fullmatch(r"[A-Z][a-z]+[A-Z][a-z]+", tok) and tok[:2] in ("Mc", "Ma", "De", "La", "Di", "Va"):
            continue                                                        # a surname: McFarland
        if re.fullmatch(r"[A-Z][a-z]+(?:[-/][A-Z]?[a-z]+)*", tok):        # an ordinary capitalised word
            continue
        if re.fullmatch(r"[A-Z][a-z]+s?\d{0,2}", tok) and len(tok) > 6:     # "Figure1", "Table2"
            continue
        if tok in (abbreviations or {}) or spoken(tok, user, abbreviations=abbreviations) != tok:   # covered
            continue
        seen[tok] += 1
    return [(t, n, t) for t, n in seen.most_common(limit)]


def starter_list(text: str, user: dict[str, str] | None = None, limit: int = 60) -> str:
    """A ready-to-edit list file for the uncovered terms of one paper."""
    lines = ["# How paperaloud should say these terms. One per line: term = how to say it",
             "# Fill in the ones a voice gets wrong, delete the rest. Save as ~/.paperaloud/pronounce.txt",
             "# (used for every paper) or pass the file with --pronounce.", ""]
    for term, n, _ in hard_words(text, user, limit):
        lines.append(f"# {term} =            (appears {n} time{'s' if n != 1 else ''})")
    return "\n".join(lines) + "\n"
