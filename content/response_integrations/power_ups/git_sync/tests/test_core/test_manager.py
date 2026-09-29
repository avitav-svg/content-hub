# Copyright 2026 Google LLC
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

from __future__ import annotations

import json
from unittest.mock import MagicMock

from TIPCommon.types import ChronicleSOAR

from ...core.definitions import Workflow
from ...core.GitSyncManager import WorkflowInstaller
from ..common import MOCKS_PATH
from ..core.product import GitSyncProduct

with open(MOCKS_PATH / "mock_data.json", encoding="utf-8") as f:
    MOCK_DATA = json.load(f)

GIT_PLAYBOOK_DATA = MOCK_DATA["git_playbook"]
LOCAL_PLAYBOOK_DATA = MOCK_DATA["local_playbook"]


def test_duplicate_step_names_matching_prevention() -> None:
    """Tests that if there are multiple steps with the exact same instance name (e.g., multiple
    containers named 'Parallel Actions 4'), they are matched to different, unique local steps
    rather than mapping to the same step, preventing structural collapse.
    """
    # Arrange
    git_workflow = Workflow(GIT_PLAYBOOK_DATA)

    git_sync_product = GitSyncProduct()
    git_sync_product.local_playbook = LOCAL_PLAYBOOK_DATA

    mock_cache = MagicMock()
    mock_cache.get.return_value = -1

    chronicle_soar = MagicMock(spec=ChronicleSOAR)
    installer = WorkflowInstaller(
        chronicle_soar=chronicle_soar,
        api=git_sync_product,
        logger=MagicMock(),
        mod_time_cache=mock_cache,
    )

    # Act
    installer.update_local_workflow(git_workflow)

    # Assert
    assert git_sync_product.saved_playbook is not None
    steps = git_sync_product.saved_playbook["steps"]
    step_1 = next(x for x in steps if x["identifier"] == "local_PA4_1")
    step_2 = next(x for x in steps if x["identifier"] == "local_PA4_2")

    # Assert that each step matched a DIFFERENT, UNIQUE local step ID using pytest asserts
    assert step_1["identifier"] != step_2["identifier"]
    assert {step_1["identifier"], step_2["identifier"]} == {
        "local_PA4_1",
        "local_PA4_2",
    }


def test_install_new_workflow_regenerates_step_identifiers() -> None:
    """Tests that a new workflow installed from git gets fresh step identifiers, so it
    doesn't share step identifiers with the workflow in the source platform, and that
    all references to the old identifiers are updated.
    """
    # Arrange
    container_id = "11111111-1111-1111-1111-111111111111"
    parallel_id = "22222222-2222-2222-2222-222222222222"
    step_id = "33333333-3333-3333-3333-333333333333"
    old_ids = {container_id, parallel_id, step_id}
    git_workflow = Workflow(
        {
            "id": 5,
            "identifier": "44444444-4444-4444-4444-444444444444",
            "originalPlaybookIdentifier": "44444444-4444-4444-4444-444444444444",
            "name": "My Block",
            "playbookType": 1,
            "categoryName": "Default",
            "environments": ["Default Environment"],
            "modificationTimeUnixTimeInMs": 1,
            "trigger": {"id": 3, "identifier": "55555555-5555-5555-5555-555555555555"},
            "steps": [
                {
                    "identifier": container_id,
                    "originalStepIdentifier": container_id,
                    "instanceName": "Parallel Actions 1",
                    "actionProvider": "ParallelActionsContainer",
                    "type": 7,
                    "parameters": [],
                    "parallelActions": [
                        {
                            "identifier": parallel_id,
                            "originalStepIdentifier": parallel_id,
                            "instanceName": "Parallel 1",
                            "actionProvider": "Flow",
                            "type": 1,
                            "parentStepContainerId": container_id,
                            "parameters": [],
                        }
                    ],
                },
                {
                    "identifier": step_id,
                    "originalStepIdentifier": step_id,
                    "instanceName": "Step 1",
                    "actionProvider": "Flow",
                    "type": 1,
                    "parameters": [
                        {"name": "Branches", "value": f'[{{"step": "{container_id}"}}]'}
                    ],
                },
            ],
            "stepsRelations": [{"fromStep": step_id, "toStep": container_id}],
        }
    )

    git_sync_product = GitSyncProduct()
    git_sync_product.local_playbook = {"name": "My Block", "modificationTimeUnixTimeInMs": 1}

    installer = WorkflowInstaller(
        chronicle_soar=MagicMock(spec=ChronicleSOAR),
        api=git_sync_product,
        logger=MagicMock(),
        mod_time_cache=MagicMock(),
    )

    # Act
    installer.install_new_workflow(git_workflow)

    # Assert
    saved = git_sync_product.saved_playbook
    assert saved is not None
    saved_json = json.dumps(saved)
    assert not any(old_id in saved_json for old_id in old_ids)

    container, step = saved["steps"]
    parallel = container["parallelActions"][0]
    new_ids = {container["identifier"], parallel["identifier"], step["identifier"]}
    assert len(new_ids) == 3

    for s in (container, parallel, step):
        assert s["originalStepIdentifier"] == s["identifier"]

    assert parallel["parentStepContainerId"] == container["identifier"]
    assert saved["stepsRelations"] == [
        {"fromStep": step["identifier"], "toStep": container["identifier"]}
    ]
    assert container["identifier"] in step["parameters"][0]["value"]
