# See the NOTICE file distributed with this work for additional information
# regarding copyright ownership.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Unit tests for genebuild expression track datachecks."""

import pyBigWig
import pytest

from ensembl.datacheck.checks.genebuild import (
    coverage_bigwig,
    gene_model_bigbed,
    splice_junction_bigbed,
)

SPLICE_AUTOSQL = """
table spliceJunction
"Splice-junction intervals and read support."
(
    string chrom; "Reference sequence name"
    uint chromStart; "Junction start, 0-based"
    uint chromEnd; "Junction end, exclusive"
    string name; "Junction identifier"
    uint score; "Display score"
    char[1] strand; "+, -, or ."
    uint unique_reads; "Unique reads"
    uint multi_reads; "Multi reads"
    string splice_motif; "Motif"
)
"""

BIGGENEPRED_AUTOSQL = """
table bigGenePred
"BigGenePred gene annotations"
(
string chrom;       "Reference sequence"
uint chromStart;    "Start position"
uint chromEnd;      "End position"
string name;        "Gene or transcript name"
uint score;         "Score"
char[1] strand;     "+ or -"
uint thickStart;    "Coding start"
uint thickEnd;      "Coding end"
uint reserved;      "RGB color"
int blockCount;     "Number of exons"
int[blockCount] blockSizes; "Exon sizes"
int[blockCount] chromStarts; "Exon starts"
string name2;       "Alternate name"
string cdsStartStat; "CDS start status"
string cdsEndStat;  "CDS end status"
int[blockCount] exonFrames; "Reading frame"
string type;        "Transcript type"
string geneName;    "Gene name"
string geneName2;   "Alternate gene name"
string geneType;    "Gene type"
)
"""


class _FakeReader:
    def __init__(self, *, is_bw=False, is_bb=False, bases=10, sql=None):
        self._is_bw = is_bw
        self._is_bb = is_bb
        self._bases = bases
        self._sql = sql
        self.closed = False

    def isBigWig(self):
        return self._is_bw

    def isBigBed(self):
        return self._is_bb

    def header(self):
        return {"nBasesCovered": self._bases}

    def chroms(self):
        return {"chr1": 1000}

    def entries(self, chrom, start, end):
        return []

    def SQL(self):
        return self._sql

    def close(self):
        self.closed = True


def test_coverage_bigwig_non_empty_passes(monkeypatch, tmp_path):
    track = tmp_path / "run.forward.bw"
    track.write_bytes(b"bigwig-bytes")
    reader = _FakeReader(is_bw=True, bases=25)
    monkeypatch.setattr(coverage_bigwig, "bb_bw_reader", lambda path: reader)

    coverage_bigwig.check_non_empty(track)
    assert reader.closed is True


def test_coverage_bigwig_non_empty_fails_on_zero_bases(monkeypatch, tmp_path):
    track = tmp_path / "run.forward.bw"
    track.write_bytes(b"bigwig-bytes")
    reader = _FakeReader(is_bw=True, bases=0)
    monkeypatch.setattr(coverage_bigwig, "bb_bw_reader", lambda path: reader)

    with pytest.raises(AssertionError, match="covers 0 bases"):
        coverage_bigwig.check_non_empty(track)


def test_coverage_bigwig_non_empty_fails_on_zero_bytes(tmp_path):
    track = tmp_path / "empty.bw"
    track.touch()

    with pytest.raises(AssertionError, match="0 bytes"):
        coverage_bigwig.check_non_empty(track)


def test_coverage_bigwig_indexed_coverage_accepts_sparse_track(tmp_path):
    track = tmp_path / "sparse.bw"
    with pyBigWig.open(str(track), "w") as writer:
        writer.addHeader([("1", 103), ("2", 101), ("empty", 0), ("scaffold", 97)])
        writer.addEntries(["1", "scaffold"], [0, 5], ends=[22, 9], values=[-4.0, 0.0])

    coverage_bigwig.check_indexed_coverage(track)


def test_coverage_bigwig_indexed_coverage_rejects_unreachable_bases(monkeypatch, tmp_path):
    track = tmp_path / "run.forward.bw"
    track.write_bytes(b"bigwig-bytes")

    class ReaderWithMissingAutosome(_FakeReader):
        def chroms(self):
            return {"1": 100, "scaffold": 100}

        def stats(self, chrom, start, end, *, type, exact):
            assert (start, end, type, exact) == (0, 100, "coverage", True)
            return [None if chrom == "1" else 0.05]

    reader = ReaderWithMissingAutosome(is_bw=True, bases=25)
    monkeypatch.setattr(coverage_bigwig, "bb_bw_reader", lambda path: reader)

    coverage_bigwig.check_non_empty(track)
    reader.closed = False
    with pytest.raises(AssertionError, match="read 5 covered bases and the header reports 25"):
        coverage_bigwig.check_indexed_coverage(track)

    assert reader.closed is True


def test_splice_junction_schema_passes_and_rejects_wrong_schema(monkeypatch, tmp_path):
    track = tmp_path / "run.splice.bb"
    track.write_bytes(b"bigbed-bytes")

    # pyBigWig.SQL() returns bytes on real BigBed files
    monkeypatch.setattr(
        splice_junction_bigbed,
        "bb_bw_reader",
        lambda path: _FakeReader(is_bb=True, bases=10, sql=SPLICE_AUTOSQL.encode("utf-8")),
    )
    splice_junction_bigbed.check_non_empty(track)
    splice_junction_bigbed.check_schema(track)

    monkeypatch.setattr(
        splice_junction_bigbed,
        "bb_bw_reader",
        lambda path: _FakeReader(is_bb=True, bases=10, sql=BIGGENEPRED_AUTOSQL),
    )
    with pytest.raises(AssertionError, match="unique_reads"):
        splice_junction_bigbed.check_schema(track)


BED12_AUTOSQL = """
table bed
"Browser Extensible Data"
   (
   string chrom;       "Reference sequence chromosome or scaffold"
   uint   chromStart;  "Start position in chromosome"
   uint   chromEnd;    "End position in chromosome"
   string name;        "Name of item."
   uint score;          "Score (0-1000)"
   char[1] strand;     "+ or - for strand"
   uint thickStart;   "Start of where display should be thick"
   uint thickEnd;     "End of where display should be thick"
   uint reserved;     "Used as itemRgb"
   int blockCount;    "Number of blocks"
   int[blockCount] blockSizes; "Comma separated list of block sizes"
   int[blockCount] chromStarts; "Start positions relative to chromStart"
   )
"""


def test_gene_model_schema_passes_and_rejects_wrong_schema(monkeypatch, tmp_path):
    track = tmp_path / "run.gene_model.bb"
    track.write_bytes(b"bigbed-bytes")

    for sql in (BED12_AUTOSQL.encode("utf-8"), BIGGENEPRED_AUTOSQL.encode("utf-8")):
        monkeypatch.setattr(
            gene_model_bigbed,
            "bb_bw_reader",
            lambda path, sql=sql: _FakeReader(is_bb=True, bases=10, sql=sql),
        )
        gene_model_bigbed.check_non_empty(track)
        gene_model_bigbed.check_schema(track)

    monkeypatch.setattr(
        gene_model_bigbed,
        "bb_bw_reader",
        lambda path: _FakeReader(is_bb=True, bases=10, sql=SPLICE_AUTOSQL),
    )
    with pytest.raises(AssertionError, match="blockCount"):
        gene_model_bigbed.check_schema(track)


def test_file_extension_markers():
    bw_exts = {arg for mark in coverage_bigwig.pytestmark for arg in mark.args}
    gm_exts = {arg for mark in gene_model_bigbed.pytestmark for arg in mark.args}
    sj_exts = {arg for mark in splice_junction_bigbed.pytestmark for arg in mark.args}

    assert bw_exts == {"bw", "bigwig"}
    assert gm_exts == {"bb", "bigbed"}
    assert sj_exts == {"bb", "bigbed"}
