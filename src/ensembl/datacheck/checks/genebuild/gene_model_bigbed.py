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
genebuild/gene_model_bigbed.py

This module performs genebuild expression gene-model BigBed (bigGenePred) checks.

Checks performed:
1. check_exist: Imported generic BigBed existence check.
2. check_validity: Imported generic BigBed validity check.
3. check_non_empty: Asserts the BigBed file is non-empty and contains >= 1 entry.
4. check_schema: Asserts the embedded AutoSql schema contains all bigGenePred fields.
"""

import re

import pytest

from ensembl.datacheck.checks.bigbed import check_exist, check_validity
from ensembl.datacheck.functions.bb_bw_utils import bb_bw_reader
from ensembl.datacheck.functions.file_checks import file_exists, file_size

pytestmark = [
    pytest.mark.file_extension("bb"),
    pytest.mark.file_extension("bigbed"),
]

_AUTOSQL_FIELD_RE = re.compile(r"^\s*\S+\s+([A-Za-z_][A-Za-z0-9_]*)\s*;")

REQUIRED_FIELDS = (
    "chrom",
    "chromStart",
    "chromEnd",
    "name",
    "score",
    "strand",
    "thickStart",
    "thickEnd",
    "reserved",
    "blockCount",
    "blockSizes",
    "chromStarts",
    "name2",
    "cdsStartStat",
    "cdsEndStat",
    "exonFrames",
    "type",
    "geneName",
    "geneName2",
    "geneType",
)


def check_non_empty(target_file):
    """Check that the gene-model BigBed file is non-empty and has at least one entry."""
    assert file_exists(target_file), "The target file does not exist."
    assert (file_size(target_file) or 0) > 0, "The target BigBed file is empty (0 bytes)."
    reader = bb_bw_reader(target_file)
    try:
        assert reader is not None and reader.isBigBed(), "The target file is not recognised as BigBed."
        has_entries = int((reader.header() or {}).get("nBasesCovered", 0)) > 0 or any(
            reader.entries(chrom, 0, length)
            for chrom, length in (reader.chroms() or {}).items()
        )
        assert has_entries, "The target BigBed file contains 0 entries."
    finally:
        if reader is not None:
            reader.close()


def check_schema(target_file):
    """Check that the gene-model BigBed embeds the required bigGenePred AutoSql fields."""
    assert file_exists(target_file), "The target file does not exist."
    reader = bb_bw_reader(target_file)
    try:
        assert reader is not None and reader.isBigBed(), "The target file is not recognised as BigBed."
        sql = reader.SQL()
    finally:
        if reader is not None:
            reader.close()

    autosql = sql.decode("utf-8", errors="replace") if isinstance(sql, bytes) else (sql or "")
    assert autosql.strip(), "Gene-model BigBed does not contain an embedded AutoSql schema."
    present = {
        match.group(1)
        for line in autosql.splitlines()
        if (match := _AUTOSQL_FIELD_RE.match(line))
    }
    missing = [field for field in REQUIRED_FIELDS if field not in present]
    assert not missing, f"Gene-model BigBed is missing required bigGenePred AutoSql fields: {missing}"
