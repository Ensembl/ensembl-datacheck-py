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

"""
genebuild/coverage_bigwig.py

This module performs genebuild expression coverage BigWig checks.

Checks performed:
1. check_exist: Imported generic BigWig existence check.
2. check_validity: Imported generic BigWig validity check.
3. check_non_empty: Asserts the BigWig file is non-empty and covers > 0 bases.
4. check_indexed_coverage: Compares bases readable through the index with the header total.
"""

import pytest

from ensembl.datacheck.checks.bigwig import check_exist, check_validity
from ensembl.datacheck.functions.bb_bw_utils import bb_bw_reader
from ensembl.datacheck.functions.file_checks import file_exists, file_size

pytestmark = [
    pytest.mark.file_extension("bw"),
    pytest.mark.file_extension("bigwig"),
]


def check_non_empty(target_file):
    """Check that the coverage BigWig file is non-empty and covers at least one base."""
    assert file_exists(target_file), "The target file does not exist."
    assert (file_size(target_file) or 0) > 0, "The target BigWig file is empty (0 bytes)."
    reader = bb_bw_reader(target_file)
    try:
        assert reader is not None and reader.isBigWig(), "The target file is not recognised as BigWig."
        assert int((reader.header() or {}).get("nBasesCovered", 0)) > 0, (
            "The target BigWig file covers 0 bases."
        )
    finally:
        if reader is not None:
            reader.close()


def check_indexed_coverage(target_file):
    """Check that pyBigWig can reach all covered bases reported in the header."""
    reader = bb_bw_reader(target_file)
    try:
        assert reader is not None and reader.isBigWig(), "The target file is not recognised as BigWig."
        expected_bases = (reader.header() or {}).get("nBasesCovered")
        assert expected_bases is not None, "The BigWig header does not report a covered-base count."

        indexed_bases = 0
        for chrom, length in reader.chroms().items():
            if length == 0:
                continue
            # Exact coverage uses the full-resolution index and returns a fraction.
            fraction, = reader.stats(chrom, 0, length, type="coverage", exact=True)
            if fraction is not None:
                indexed_bases += round(fraction * length)

        assert indexed_bases == expected_bases, (
            f"BigWig indexed coverage mismatch: pyBigWig read {indexed_bases:,} covered bases "
            f"and the header reports {expected_bases:,}. BedGraph must be sorted before making Bigwig"
        )
    finally:
        if reader is not None:
            reader.close()
