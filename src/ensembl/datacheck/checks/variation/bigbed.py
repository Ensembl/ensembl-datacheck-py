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
variation/bigbed.py

This module performs variation-specific BigBed checks.

Checks performed:
1. check_exist: Imported generic BigBed existence check.
2. check_validity: Imported generic BigBed validity check.
3. check_compare_count_with_source: Compares BigBed variant count against source VCF variant count.
4. check_variant_exist_from_source: Confirms source VCF variants are represented in BigBed.
5. check_field_layout: Checks the field count and field types of sampled entries.
6. check_extent: Checks structural variant extent against the entry coordinates.
7. check_variant_group: Checks variant group is < 10 (short) or > 10 (structural).
"""

import shutil
import subprocess
import warnings
import pytest 
import re
from ensembl.datacheck.checks.bigbed import check_exist, check_validity
from ensembl.datacheck.functions.file_checks import file_exists
from ensembl.datacheck.functions.bb_bw_utils import bb_bw_reader
from ensembl.datacheck.functions.utils import EnsemblDatacheckWarning
from ensembl.datacheck.functions.vcf_utils import (
    get_vcf_variant_count
)

# module level marker to select test per filetype and dataset type
pytestmark = [ 
               pytest.mark.file_extension("bb"), 
               pytest.mark.file_extension("bigbed")
            ]

# BED fields after chromosome/start/end, with their autoSql types
# (see vcf_prepper assets/*_bedfields.json). Short variants have the first 6, structural variants all 7.
EXTRA_FIELDS = {
    "id": "string",
    "variety": "lstring",
    "reference": "lstring",
    "alts": "lstring",
    "group": "ubyte",
    "severity": "lstring",
    "extent": "int",
}
EXPECTED_EXTRA_FIELD_COUNT = {
    "short_variants": 6,
    "structural_variants": 7,
}
MAX_REPORTED_FAILURES = 10
# Insertions and breakpoints are placed on a single point (end == start)
POINT_VARIETY_SUFFIXES = ("insertion", "breakpoint")
# A stricter check for integer fields: optional minus sign followed by one or more digits.
INTEGER_FIELD = re.compile(r"-?[0-9]+")
UNSIGNED_INTEGER_FIELD = re.compile(r"[0-9]+")


def _field_type_error(value: str, field_type: str) -> str | None:
    """Return why value is not valid for an autoSql field type, or None if it is valid."""
    if field_type == "string":
        return None if value else "is empty"
    if field_type == "lstring":
        return None
    if field_type == "int":
        return None if INTEGER_FIELD.fullmatch(value) else "is not an integer"
    if field_type == "ubyte":
        if not UNSIGNED_INTEGER_FIELD.fullmatch(value) or int(value) > 255:
            return "is not an unsigned byte (0-255)"
        return None
    raise ValueError(f"Unknown field type '{field_type}'")


@pytest.fixture(scope="module")
def expected_extra_field_count(request: pytest.FixtureRequest) -> int:
    """
    Number of BED fields expected after chromosome/start/end for --dataset-type.

    Raises:
        ValueError: If --dataset-type is not one of EXPECTED_EXTRA_FIELD_COUNT.
    """
    dataset_type = request.config.getoption("dataset_type")
    if dataset_type not in EXPECTED_EXTRA_FIELD_COUNT:
        raise ValueError(
            "--dataset-type must be one of "
            f"{', '.join(EXPECTED_EXTRA_FIELD_COUNT)} to check the BigBed field layout."
        )
    return EXPECTED_EXTRA_FIELD_COUNT[dataset_type]


@pytest.fixture(scope="module")
def target_entries_subsample(target_file, source_file, request: pytest.FixtureRequest) -> list[tuple[str, int, int, list[str]]]:
    """
    BigBed entries for the variants sampled from the source VCF.

    For each sampled source variant, only the BigBed region around its position is
    read, and the entry with the same ID is kept.

    Args:
        target_file (pathlib.Path or None): Path to target BigBed file.
        source_file (pathlib.Path or None): Path to source VCF file.
        request (pytest.FixtureRequest): Used to load source_variants_subsample
            only once source_file is known to be set.

    Returns:
        list: (chrom, start, end, extra fields) per matched entry.

    Raises:
        ValueError: If source_file is not provided.
        AssertionError: If the target file is missing or not a readable BigBed.
    """
    if source_file is None:
        raise ValueError("--source-file is required to sample BigBed entries.")

    assert file_exists(target_file), "The target file does not exist."
    source_variants_subsample = request.getfixturevalue("source_variants_subsample")

    reader = bb_bw_reader(target_file)
    assert reader is not None, "Could not open target file as BigBed."
    entries = []
    try:
        assert reader.isBigBed(), "The target file is not recognised as BigBed."
        chroms = reader.chroms()
        for variant_id, variant in source_variants_subsample.items():
            chrom = variant["chrom"]
            if chrom not in chroms:
                continue
            start = variant["pos"] - 1
            for entry_start, entry_end, rest in reader.entries(chrom, start, start + 2) or []:
                fields = rest.split("\t")
                if fields[0] == variant_id:
                    entries.append((chrom, entry_start, entry_end, fields))
    finally:
        reader.close()

    if not entries:
        warnings.warn(
            EnsemblDatacheckWarning(
                "No BigBed entries matched the sampled source variants; no entries were checked. "
                "Consider increasing max_random_regions or --subsample-size.",
                "bigbed",
                "target_entries_subsample",
            )
        )
    return entries


def _assert_no_failures(failures: list[str], message: str) -> None:
    assert not failures, (
        f"{message} Showing up to {MAX_REPORTED_FAILURES}: "
        + "; ".join(failures[:MAX_REPORTED_FAILURES])
    )


def _get_bigbed_variant_count(target_file):
    """
    Get BigBed item count from target_file using bigBedInfo.

    Args:
        target_file (pathlib.Path or str): Path to target BigBed file.

    Returns:
        int: Total number of entries reported by bigBedInfo.

    Raises:
        AssertionError: If bigBedInfo is unavailable, command fails, or
            itemCount cannot be parsed.
    """
    assert shutil.which("bigBedInfo") is not None, "bigBedInfo is required but not available in PATH."

    process = subprocess.run(
        ["bigBedInfo", str(target_file)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.returncode == 0, (
        "Could not get item count from target BigBed using bigBedInfo: "
        f"{process.stderr.strip()}"
    )

    for line in process.stdout.splitlines():
        if "itemCount" in line:
            value = line.split(":", 1)[1].replace(",", "").strip()
            try:
                return int(value)
            except ValueError as exc:
                raise AssertionError(
                    f"Could not parse itemCount from bigBedInfo output: '{line}'"
                ) from exc

    raise AssertionError("Could not find itemCount in bigBedInfo output.")


@pytest.mark.dataset_type('short_variants')
@pytest.mark.dataset_type('structural_variants')
def check_compare_count_with_source(target_file, source_file):
    """
    Compare target BigBed item count with source VCF variant count.

    The check asserts:
    - source_file is provided
    - bigBed_count / vcf_count > min_count_ratio (default 0.95)
    - if source VCF count is 0, target BigBed count must also be 0

    Args:
        target_file (pathlib.Path or None): Path to target BigBed file.
        source_file (pathlib.Path or None): Path to source VCF file.

    Warns:
        EnsemblDatacheckWarning: If source VCF count is 0 and ratio comparison
            is skipped.

    Raises:
        AssertionError: If inputs are missing/invalid, if count ratio is below
            threshold, or if source count is 0 while BigBed count is non-zero.
    """
    assert file_exists(target_file), "The target file does not exist."
    assert source_file is not None, "A source file is required (--source-file)."
    assert file_exists(source_file), "The source file does not exist."

    vcf_count = get_vcf_variant_count(source_file)
    bigbed_count = _get_bigbed_variant_count(target_file)
    min_count_ratio = 0.95

    if vcf_count == 0:
        warnings.warn(
            EnsemblDatacheckWarning(
                "Source VCF has 0 variants; ratio comparison is skipped.",
                "bigbed",
                "check_compare_count_with_source",
            )
        )
        assert bigbed_count == 0, (
            "Source VCF has 0 variants but BigBed has "
            f"{bigbed_count} entries."
        )
        return

    observed_ratio = bigbed_count / vcf_count
    assert observed_ratio > min_count_ratio, (
        f"BigBed to VCF count ratio is too low: {observed_ratio:.4f} "
        f"(bigBed={bigbed_count}, vcf={vcf_count}, required>{min_count_ratio})."
    )


@pytest.mark.dataset_type('short_variants')
@pytest.mark.dataset_type('structural_variants')
def check_variant_exist_from_source(target_file, source_variants_subsample):
    """
    Check that sampled source variants exist in target BigBed entries.

    Args:
        target_file (pathlib.Path or None): Path to target BigBed file.
        source_variants_subsample (dict): A subsample of variants from the source file to check.

    Warns:
        EnsemblDatacheckWarning: If no source variants are sampled; validation
            is skipped in that case.

    Raises:
        AssertionError: If required files are missing, unreadable, or sampled
            source variants are not represented in BigBed.
    """
    assert file_exists(target_file), "The target file does not exist."

    if not source_variants_subsample:
        warnings.warn(
            EnsemblDatacheckWarning(
                "No source variants were sampled; no BigBed ID comparisons were performed. "
                "Consider increasing max_random_regions.",
                "bigbed",
                "check_variant_exist_from_source",
            )
        )
        return

    reader = None
    try:
        reader = bb_bw_reader(target_file)
        assert reader is not None, "Could not open target file as BigBed."
        assert reader.isBigBed(), "The target file is not recognised as BigBed."

        for variant_id in source_variants_subsample:
            chrom = source_variants_subsample[variant_id]["chrom"]
            start = source_variants_subsample[variant_id]["pos"] - 1
            end = start + 2

            bb_entries = reader.entries(chrom, start, end)
            if bb_entries is None or len(bb_entries) < 1:
                raise AssertionError(
                    "bigBed entries do not exist or do not match source - "
                    f"{chrom}:{start}-{end}"
                )

            ids_in_bb = []
            for bb_entry in bb_entries:
                bb_entry_id = bb_entry[2].split("\t")[0]
                ids_in_bb.append(bb_entry_id)

            assert variant_id in ids_in_bb, (
                f"Variant ID '{variant_id}' was not found in BigBed entries for "
                f"{chrom}:{start}-{end}. IDs found: "
                f"{ids_in_bb[:10]}{'...' if len(ids_in_bb) > 10 else ''}"
            )
    finally:
        if reader is not None:
            reader.close()


@pytest.mark.dataset_type('short_variants')
@pytest.mark.dataset_type('structural_variants')
def check_field_layout(target_entries_subsample, expected_extra_field_count):
    """
    Check that entries have the expected extra fields, each of the right type.

    The check asserts:
    - each entry has 6 fields after chromosome/start/end for short variants,
      and 7 (with extent) for structural variants
    - each field value matches its type in EXTRA_FIELDS:
        * string: not empty
        * lstring: any value
        * ubyte (group): integer 0-255
        * int (extent): signed integer

    Args:
        target_entries_subsample (list): BigBed entries of the sampled source variants.
        expected_extra_field_count (int): Expected number of fields after chromosome/start/end.

    Raises:
        AssertionError: If any entry has the wrong number of fields or a field of the wrong type.
    """
    field_types = list(EXTRA_FIELDS.items())[:expected_extra_field_count]
    failures = []
    for chrom, start, _, fields in target_entries_subsample:
        label = f"{chrom}:{start}"
        if len(fields) != expected_extra_field_count:
            failures.append(f"{label} has {len(fields)} fields, expected {expected_extra_field_count}")
            continue
        for (name, field_type), value in zip(field_types, fields):
            error = _field_type_error(value, field_type)
            if error:
                failures.append(f"{label} {name}='{value}' {error} ({field_type})")

    _assert_no_failures(failures, f"{len(failures)} entries have an invalid field layout.")


@pytest.mark.dataset_type('short_variants')
@pytest.mark.dataset_type('structural_variants')
def check_variant_group(target_entries_subsample, request: pytest.FixtureRequest):
    """
    Check that variant groups are in the range for the dataset type.

    The check asserts:
    - short variants: group < 10
    - structural variants: group > 10

    Args:
        target_entries_subsample (list): BigBed entries of the sampled source variants.
        request (pytest.FixtureRequest): Used to read --dataset-type.

    Raises:
        ValueError: If dataset_type is not one of short_variants or structural_variants.
        AssertionError: If any entry has a group outside the range.
    """
    dataset_type = request.config.getoption("dataset_type")
    if dataset_type == "short_variants":
        in_range, expected = (lambda group: group < 10), "less than 10"
    elif dataset_type == "structural_variants":
        in_range, expected = (lambda group: group > 10), "greater than 10"
    else:
        raise ValueError("--dataset-type must be short_variants or structural_variants to check variant groups.")

    group_index = list(EXTRA_FIELDS).index("group")
    failures = []
    for chrom, start, _, fields in target_entries_subsample:
        if len(fields) <= group_index or not UNSIGNED_INTEGER_FIELD.fullmatch(fields[group_index]):
            continue  # reported by check_field_layout
        group = int(fields[group_index])
        if not in_range(group):
            failures.append(f"{fields[0]} ({chrom}:{start}) group={group}")

    _assert_no_failures(failures, f"{len(failures)} entries have a group not {expected}.")


@pytest.mark.dataset_type('structural_variants')
def check_extent(target_entries_subsample):
    """
    Check that structural variant extent is positive and consistent with the coordinates.

    The check asserts:
    - extent > 0
    - extent == end - start, unless the variety is an insertion or breakpoint
      (these are placed on a single point, so extent is the only record of their length)

    Args:
        target_entries_subsample (list): BigBed entries of the sampled source variants.

    Raises:
        AssertionError: If any entry has an invalid extent.
    """
    names = list(EXTRA_FIELDS)
    failures = []
    for chrom, start, end, fields in target_entries_subsample:
        if len(fields) != len(names):
            continue  # reported by check_field_layout
        named = dict(zip(names, fields))
        if not INTEGER_FIELD.fullmatch(named["extent"]):
            continue  # reported by check_field_layout
        label = f"{named['id']} ({chrom}:{start}-{end})"
        extent = int(named["extent"])
        is_point = named["variety"].endswith(POINT_VARIETY_SUFFIXES)

        if extent <= 0:
            failures.append(f"{label} has extent {extent}")
        elif not is_point and extent != end - start:
            failures.append(f"{label} extent {extent} != end - start {end - start}")

    _assert_no_failures(failures, f"{len(failures)} entries have an invalid extent.")
