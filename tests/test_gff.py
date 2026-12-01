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

"""Tests for generic GFF checks."""

from gzip import open as gzip_open

import pysam
import pytest

from ensembl.datacheck.checks import gff


def _write_gff(path, record="1\tEnsembl\tenhancer\t1\t10\t.\t.\t.\tID=ENSR1"):
    with gzip_open(path, "wt", encoding="utf-8") as gff_file:
        gff_file.write(f"{record}\n")


def _write_bgzipped_and_indexed_gff(path):
    uncompressed_file = path.with_suffix("")
    uncompressed_file.write_text("1\tEnsembl\tenhancer\t1\t10\t.\t.\t.\tID=ENSR1\n")
    pysam.tabix_compress(str(uncompressed_file), str(path), force=True)
    pysam.tabix_index(str(path), preset="gff", csi=True, force=True)


def test_generic_gff_checks_accept_target_and_source(tmp_path):
    target_file = tmp_path / "target.gff.gz"
    source_file = tmp_path / "source.gff.gz"
    _write_gff(target_file)
    _write_gff(source_file, "1\tEnsembl\tenhancer\t1\t1\t.\t.\t.\tID=ENSR1")

    gff.check_exist(target_file, source_file)
    gff.check_has_gff_gz_extension(target_file, source_file)
    gff.check_validity(target_file, source_file)


@pytest.mark.parametrize(
    "record,column_count",
    [
        ("1\tEnsembl\tenhancer\t1\t10\t.\t.\t.", 8),
        ("1\tEnsembl\tenhancer\t1\t10\t.\t.\t.\tID=ENSR2\t", 10),
        ("1 Ensembl enhancer 1 10 . . . ID=ENSR2", 1),
    ],
)
def test_check_validity_rejects_wrong_column_count(tmp_path, record, column_count):
    target_file = tmp_path / "target.gff.gz"
    source_file = tmp_path / "source.gff.gz"
    _write_gff(target_file)
    _write_gff(source_file, f"##gff-version 3\n{record}")

    with pytest.raises(
        AssertionError, match=rf"source\.gff\.gz at line 2.*found {column_count}\."
    ):
        gff.check_validity(target_file, source_file)


def test_check_validity_counts_columns_only_in_feature_rows(tmp_path):
    target_file = tmp_path / "target.gff"
    target_file.write_text(
        "##gff-version 3\n# comment\n\n"
        "1\tEnsembl\tenhancer\t1\t4\t.\t.\t.\tID=ENSR1\n"
        "##FASTA\n>1\nACGT\n",
        encoding="utf-8",
    )

    gff.check_validity(target_file, None)


@pytest.mark.parametrize(
    "start,end", [(0, 10), (-1, 10), (10, 9), (".", 10), (1, ".")]
)
def test_check_validity_rejects_invalid_coordinates(tmp_path, start, end):
    target_file = tmp_path / "target.gff.gz"
    source_file = tmp_path / "source.gff.gz"
    _write_gff(target_file)
    _write_gff(
        source_file, f"1\tEnsembl\tenhancer\t{start}\t{end}\t.\t.\t.\tID=ENSR2"
    )

    with pytest.raises(AssertionError, match=r"source\.gff\.gz"):
        gff.check_validity(target_file, source_file)


def test_check_validity_reports_gff_reader_failure(monkeypatch, tmp_path):
    target_file = tmp_path / "target.gff.gz"
    _write_gff(target_file)
    monkeypatch.setattr(
        gff,
        "gff_reader",
        lambda path: (_ for _ in ()).throw(ValueError("invalid GFF")),
    )

    with pytest.raises(AssertionError, match="Could not parse GFF file"):
        gff.check_validity(target_file, None)


def test_bgzf_and_index_checks_accept_indexed_gff(tmp_path):
    target_file = tmp_path / "target.gff.gz"
    _write_bgzipped_and_indexed_gff(target_file)

    gff.check_is_bgzf_gff_file(target_file, None)
    gff.check_has_valid_index_file(target_file, None)


def test_bgzf_and_index_checks_reject_plain_gzip_and_missing_index(tmp_path):
    target_file = tmp_path / "target.gff.gz"
    _write_gff(target_file)

    with pytest.raises(AssertionError, match="BGZF-compressed"):
        gff.check_is_bgzf_gff_file(target_file, None)
    with pytest.raises(AssertionError, match="Could not find an index file"):
        gff.check_has_valid_index_file(target_file, None)
