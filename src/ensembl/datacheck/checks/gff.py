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

"""Generic GFF checks.

Checks performed:
1. check_exist: Confirms the target and optional source files exist.
2. check_has_gff_gz_extension: Confirms files use ``.gff3.gz``.
3. check_is_bgzf_gff_file: Confirms files use BGZF compression.
4. check_has_valid_index_file: Confirms files have a readable CSI or TBI index.
5. check_gff_version: Confirms the first line is ``##gff-version 3``.
6. check_validity: Confirms files can be parsed and checks feature column counts
   and coordinates.
"""

from gzip import open as gzip_open
from pathlib import Path

from pysam import TabixFile

from ensembl.datacheck.functions.file_checks import file_exists
from ensembl.datacheck.functions.gff_utils import gff_reader

__all__ = [
    "check_exist",
    "check_gff_version",
    "check_has_gff_gz_extension",
    "check_has_valid_index_file",
    "check_is_bgzf_gff_file",
    "check_validity",
]


def _is_bgzf_compressed_file(file_path: Path) -> bool:
    """Return whether a gzip file has the BGZF ``BC`` extra subfield."""
    with file_path.open("rb") as gff_file:
        header = gff_file.read(12)
        if len(header) != 12 or header[:3] != b"\x1f\x8b\x08" or not header[3] & 0x04:
            return False

        extra_length = int.from_bytes(header[10:12], byteorder="little")
        extra_fields = gff_file.read(extra_length)

    field_offset = 0
    while field_offset + 4 <= len(extra_fields):
        field_identifier = extra_fields[field_offset : field_offset + 2]
        field_length = int.from_bytes(
            extra_fields[field_offset + 2 : field_offset + 4], byteorder="little"
        )
        field_end = field_offset + 4 + field_length
        if field_end > len(extra_fields):
            return False
        if field_identifier == b"BC" and field_length == 2:
            return True
        field_offset = field_end

    return False


def check_exist(target_file: Path | None, source_file: Path | None) -> None:
    """Check that the target and optional source GFF files exist.

    Args:
        target_file: Path to the target GFF file.
        source_file: Optional path to a source GFF file.

    Raises:
        AssertionError: If a supplied file is missing.
    """
    assert file_exists(target_file), "The target GFF file does not exist."
    if source_file is not None:
        assert file_exists(source_file), "The source GFF file does not exist."


def check_has_gff_gz_extension(
    target_file: Path | None, source_file: Path | None
) -> None:
    """Check that supplied GFF files use the ``.gff3.gz`` extension.

    Args:
        target_file: Path to the target GFF file.
        source_file: Optional path to a source GFF file.

    Raises:
        AssertionError: If a supplied file has an unsupported suffix.
    """
    for file_path in (target_file, source_file):
        if file_path is None:
            continue
        assert file_path.suffixes[-2:] == [".gff3", ".gz"], (
            f"Expected a .gff3.gz extension: {file_path}"
        )


def check_is_bgzf_gff_file(target_file: Path | None, source_file: Path | None) -> None:
    """Check that supplied GFF files use BGZF compression.

    Args:
        target_file: Path to the target GFF file.
        source_file: Optional path to a source GFF file.

    Raises:
        AssertionError: If a supplied file cannot be read as a BGZF file.
    """
    for file_path in (target_file, source_file):
        if file_path is None:
            continue

        try:
            is_bgzf_compressed = _is_bgzf_compressed_file(file_path)
        except OSError as exc:
            raise AssertionError(
                f"File is not identified as BGZF-compressed: {file_path}"
            ) from exc

        assert is_bgzf_compressed, (
            f"File is not identified as BGZF-compressed: {file_path}"
        )


def check_has_valid_index_file(
    target_file: Path | None, source_file: Path | None
) -> None:
    """Check that supplied GFF files have readable CSI or TBI indexes.

    Args:
        target_file: Path to the target GFF file.
        source_file: Optional path to a source GFF file.

    Raises:
        AssertionError: If an index is absent or cannot be read as a Tabix
            index.
    """
    for file_path in (target_file, source_file):
        if file_path is None:
            continue

        csi_path = Path(f"{file_path}.csi")
        tbi_path = Path(f"{file_path}.tbi")
        if file_exists(csi_path):
            index_file = csi_path
        elif file_exists(tbi_path):
            index_file = tbi_path
        else:
            raise AssertionError(
                f"Could not find an index file for GFF file {file_path}."
            )

        try:
            with TabixFile(filename=str(file_path), index=str(index_file)):
                pass
        except (OSError, ValueError) as exc:
            raise AssertionError(
                f"Could not read GFF index file: {index_file}"
            ) from exc


def check_gff_version(target_file: Path | None, source_file: Path | None) -> None:
    """Check that the first line of each supplied GFF is ``##gff-version 3``."""
    for file_path in (target_file, source_file):
        if file_path is None:
            continue

        open_gff = gzip_open if file_path.suffix == ".gz" else open
        try:
            with open_gff(file_path, "rt", encoding="utf-8") as gff_file:
                first_line = gff_file.readline().rstrip("\r\n")
        except (OSError, EOFError, UnicodeError) as exc:
            raise AssertionError(f"Could not read GFF header: {file_path}") from exc

        assert first_line == "##gff-version 3", (
            f"Expected '##gff-version 3' on line 1 of {file_path}, found {first_line!r}."
        )


def check_validity(target_file: Path | None, source_file: Path | None) -> None:
    """Check GFF parsing, feature column counts, and coordinates.

    Args:
        target_file: Path to the target GFF file.
        source_file: Optional path to a source GFF file.

    Raises:
        AssertionError: If a file cannot be parsed, a feature row does not have
            nine tab-separated columns, or a feature violates ``1 <= start <= end``.
    """
    for file_path in (target_file, source_file):
        if file_path is None:
            continue

        try:
            open_gff = gzip_open if file_path.suffix == ".gz" else open
            with open_gff(file_path, "rt", encoding="utf-8") as gff_file:
                for line_number, line in enumerate(gff_file, start=1):
                    row = line.rstrip("\r\n")
                    if row == "##FASTA" or row.startswith(">"):
                        break
                    if not row or row.startswith("#"):
                        continue
                    column_count = row.count("\t") + 1
                    assert column_count == 9, (
                        f"Invalid GFF feature row in {file_path} at line {line_number}. "
                        f"Expected 9 tab-separated columns, found {column_count}."
                    )
            gff_db = gff_reader(file_path)
        except AssertionError:
            raise
        except Exception as exc:
            raise AssertionError(f"Could not parse GFF file: {file_path}") from exc

        for feature in gff_db.all_features():
            start, end = feature.start, feature.end
            assert start is not None and end is not None and 1 <= start <= end, (
                f"Invalid GFF coordinates in {file_path} for feature {feature.id!r} "
                f"on {feature.seqid!r} (start={start}, end={end}). "
                "Expected 1 <= start <= end."
            )
