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
genebuild/splice_junction_bigbed.py

This module performs variation-specific BigBed checks.

Checks performed:
1. check_exist: Imported generic BigBed existence check.
2. check_validity: Imported generic BigBed validity check.
3. ???????
"""

from ensembl.datacheck.checks.bigbed import check_exist, check_validity
