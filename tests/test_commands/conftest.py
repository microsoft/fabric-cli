# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import argparse
import json
import os
import re
from pathlib import Path
from unittest.mock import patch

import pytest
import requests
import vcr  # type: ignore
import time

import fabric_cli.commands.fs.fab_fs_import as fab_fs_import
import fabric_cli.commands.fs.fab_fs_mkdir as fab_fs_mkdir
import fabric_cli.commands.fs.fab_fs_rm as fab_fs_rm
import fabric_cli.core.fab_state_config as state_config
from fabric_cli.core import fab_constant
from fabric_cli.core import fab_handle_context as handle_context
from fabric_cli.core.fab_auth import FabAuth
from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.core.hiearchy.fab_hiearchy import Item, Tenant, Workspace
from fabric_cli.core.fab_types import (
    ItemType,
    VICMap,
    VirtualItemContainerType,
    VirtualWorkspaceType,
    VWIMap,
)
from tests.test_commands.commands_parser import CLIExecutor
from tests.test_commands.data.models import EntityMetadata
from tests.test_commands.data.static_test_data import (
    StaticTestData,
    get_mock_data,
    get_static_data,
)
from tests.test_commands.processors import (
    generate_random_string,
    process_request,
    process_response,
    update_generated_name_with_special_character,
)
from tests.test_commands.utils import (
    cli_path_join,
    normalize_fabric_operation_uri,
    set_vcr_mode_env,
)

ALL_ITEM_TYPES = [
    ItemType.DATA_PIPELINE,
    ItemType.ENVIRONMENT,
    ItemType.EVENTHOUSE,
    ItemType.EVENTSTREAM,
    ItemType.KQL_DASHBOARD,
    ItemType.KQL_QUERYSET,
    ItemType.LAKEHOUSE,
    ItemType.ML_EXPERIMENT,
    ItemType.ML_MODEL,
    ItemType.MIRRORED_DATABASE,
    ItemType.NOTEBOOK,
    ItemType.REFLEX,
    ItemType.REPORT,
    ItemType.SQL_DATABASE,
    ItemType.SEMANTIC_MODEL,
    ItemType.SPARK_JOB_DEFINITION,
    ItemType.WAREHOUSE,
    ItemType.COPYJOB,
    ItemType.GRAPHQLAPI,
    ItemType.DATAFLOW,
    ItemType.COSMOS_DB_DATABASE,
    ItemType.USER_DATA_FUNCTION,
    ItemType.DIGITAL_TWIN_BUILDER,
    ItemType.DIGITAL_TWIN_BUILDER_FLOW,
    ItemType.GRAPH_QUERY_SET,
    ItemType.MAP,
    ItemType.GRAPH_MODEL,
    ItemType.ONTOLOGY,
    ItemType.ANOMALY_DETECTOR,
    ItemType.APP_BACKEND,
    ItemType.EVENT_SCHEMA_SET,
    ItemType.ORG_APP,
    # ItemType.PLAN,
    ItemType.DATA_BUILD_TOOL_JOB,
    ItemType.DEPLOYMENT_PLAN,
    ItemType.DATA_AGENT,
    ItemType.OPERATIONS_AGENT,
]

item_type_paramerter = pytest.mark.parametrize("item_type", ALL_ITEM_TYPES)

basic_item_parametrize = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DEPLOYMENT_PLAN,
        ItemType.DATA_PIPELINE,
        ItemType.ENVIRONMENT,
        ItemType.EVENTSTREAM,
        ItemType.KQL_DASHBOARD,
        ItemType.KQL_QUERYSET,
        ItemType.ML_EXPERIMENT,
        ItemType.ML_MODEL,
        ItemType.MIRRORED_DATABASE,
        ItemType.NOTEBOOK,
        ItemType.REFLEX,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.COSMOS_DB_DATABASE,
        ItemType.USER_DATA_FUNCTION,
        ItemType.DIGITAL_TWIN_BUILDER,
        ItemType.DIGITAL_TWIN_BUILDER_FLOW,
        ItemType.GRAPH_QUERY_SET,
        ItemType.MAP,
        ItemType.GRAPH_MODEL,
        ItemType.ONTOLOGY,
        ItemType.ANOMALY_DETECTOR,
        ItemType.APP_BACKEND,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        # ItemType.PLAN,
        ItemType.DATA_BUILD_TOOL_JOB,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

import_update_existing_item_success_params = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DEPLOYMENT_PLAN,
        ItemType.DATA_PIPELINE,
        ItemType.ENVIRONMENT,
        ItemType.EVENTSTREAM,
        ItemType.KQL_DASHBOARD,
        ItemType.KQL_QUERYSET,
        ItemType.MIRRORED_DATABASE,
        ItemType.NOTEBOOK,
        ItemType.REFLEX,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.COSMOS_DB_DATABASE,
        ItemType.USER_DATA_FUNCTION,
        ItemType.DIGITAL_TWIN_BUILDER,
        ItemType.DIGITAL_TWIN_BUILDER_FLOW,
        ItemType.LAKEHOUSE,
        ItemType.GRAPH_MODEL,
        ItemType.ONTOLOGY,
        ItemType.ANOMALY_DETECTOR,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        ItemType.DATA_BUILD_TOOL_JOB,
        # ItemType.PLAN,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

import_create_new_item_success_params = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.NOTEBOOK,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.DATA_PIPELINE,
        ItemType.REPORT,
        ItemType.SEMANTIC_MODEL,
        ItemType.KQL_DATABASE,
        ItemType.KQL_QUERYSET,
        ItemType.EVENTHOUSE,
        ItemType.MIRRORED_DATABASE,
        ItemType.REFLEX,
        ItemType.KQL_DASHBOARD,
        ItemType.SQL_DATABASE,
        ItemType.COSMOS_DB_DATABASE,
        ItemType.USER_DATA_FUNCTION,
        ItemType.DIGITAL_TWIN_BUILDER,
        ItemType.DIGITAL_TWIN_BUILDER_FLOW,
        ItemType.LAKEHOUSE,
        ItemType.ENVIRONMENT,
        ItemType.GRAPH_MODEL,
        ItemType.ONTOLOGY,
        ItemType.DATA_BUILD_TOOL_JOB,
        ItemType.ANOMALY_DETECTOR,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        # ItemType.PLAN,
        ItemType.DEPLOYMENT_PLAN,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

import_create_new_item_fail_params = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DASHBOARD,
        ItemType.DATAMART,
        ItemType.MIRRORED_WAREHOUSE,
        ItemType.ML_EXPERIMENT,
        ItemType.ML_MODEL,
        ItemType.PAGINATED_REPORT,
        ItemType.SQL_ENDPOINT,
        ItemType.WAREHOUSE,
    ],
)

import_item_wrong_format_fail_params = pytest.mark.parametrize(
    "item_type",
    [
        (ItemType.NOTEBOOK),
        (ItemType.SPARK_JOB_DEFINITION),
        (ItemType.SEMANTIC_MODEL),
        (ItemType.DATA_PIPELINE),
        (ItemType.LAKEHOUSE),
    ],
)

rm_item_without_force_cancel_operation_success_params = pytest.mark.parametrize(
    "item_type",
    [
        item_type
        for item_type in ALL_ITEM_TYPES
        if item_type != ItemType.REPORT
        and item_type != ItemType.DIGITAL_TWIN_BUILDER_FLOW
    ],
)

unsupported_item_failure_params = pytest.mark.parametrize(
    "unsupported_item_type",
    [
        ItemType.DASHBOARD,
        ItemType.DATAMART,
        ItemType.MIRRORED_WAREHOUSE,
        ItemType.PAGINATED_REPORT,
        ItemType.SQL_ENDPOINT,
    ],
)

mkdir_item_with_creation_payload_success_params = pytest.mark.parametrize(
    "item_type,params,expected_assertions",
    [
        (ItemType.LAKEHOUSE, "enableSchemas=true", ["defaultSchema"]),
        (
            ItemType.WAREHOUSE,
            "enableCaseInsensitive=true",
            ["Latin1_General_100_CI_AS_KS_WS_SC_UTF8"],
        ),
        (ItemType.WAREHOUSE, "", ["Latin1_General_100_BIN2_UTF8"]),
        (ItemType.REPORT, "", ["_auto"]),
    ],
)

mv_item_to_item_success_params = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DEPLOYMENT_PLAN,
        ItemType.DATA_PIPELINE,
        ItemType.KQL_DASHBOARD,
        ItemType.KQL_QUERYSET,
        ItemType.MIRRORED_DATABASE,
        ItemType.NOTEBOOK,
        ItemType.REFLEX,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.COSMOS_DB_DATABASE,
        ItemType.USER_DATA_FUNCTION,
        ItemType.MAP,
        ItemType.ENVIRONMENT,
        # ItemType.GRAPH_MODEL,
        # ItemType.ONTOLOGY,
        ItemType.DATA_BUILD_TOOL_JOB,
        ItemType.ANOMALY_DETECTOR,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        # ItemType.PLAN,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

mv_item_to_item_unsupported_failure_params = pytest.mark.parametrize(
    "unsupported_item_type",
    [
        ItemType.EVENTHOUSE,
        ItemType.KQL_DATABASE,
        ItemType.EVENTSTREAM,
    ],
)

mv_item_to_item_type_mismatch_failure_params = pytest.mark.parametrize(
    "source_type,target_type",
    [
        (ItemType.NOTEBOOK, ItemType.DATA_PIPELINE),
        (ItemType.REPORT, ItemType.LAKEHOUSE),
        (ItemType.SEMANTIC_MODEL, ItemType.WAREHOUSE),
    ],
)

mv_item_within_workspace_rename_success_params = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DEPLOYMENT_PLAN,
        ItemType.DATA_PIPELINE,
        ItemType.KQL_DASHBOARD,
        ItemType.KQL_QUERYSET,
        ItemType.MIRRORED_DATABASE,
        ItemType.NOTEBOOK,
        ItemType.REFLEX,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.COSMOS_DB_DATABASE,
        ItemType.USER_DATA_FUNCTION,
        ItemType.MAP,
        ItemType.ENVIRONMENT,
        # ItemType.GRAPH_MODEL,
        # ItemType.ONTOLOGY,
        ItemType.DATA_BUILD_TOOL_JOB,
        ItemType.ANOMALY_DETECTOR,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        # ItemType.PLAN,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

get_item_with_properties_success_params = pytest.mark.parametrize(
    "item_type,expected_properties",
    [
        (
            ItemType.ENVIRONMENT,
            ["properties", "publishDetails", "connections", "published", "staging"],
        ),
        (
            ItemType.LAKEHOUSE,
            [
                "properties",
                "oneLakeTablesPath",
                "oneLakeFilesPath",
                "sqlEndpointProperties",
            ],
        ),
        (ItemType.WAREHOUSE, ["properties"]),
        (ItemType.KQL_DATABASE, ["properties"]),
        (ItemType.SQL_DATABASE, ["properties"]),
        (
            ItemType.MIRRORED_DATABASE,
            ["definition", "connections", "status", "tablesStatus"],
        ),
    ],
)

get_item_warning_behavior_success_params = pytest.mark.parametrize(
    "item_type,expects_warning",
    [
        (ItemType.MIRRORED_DATABASE, True),
        (ItemType.NOTEBOOK, True),
        (ItemType.DATA_PIPELINE, True),
        (ItemType.LAKEHOUSE, True),
        (ItemType.ENVIRONMENT, True),
        (ItemType.WAREHOUSE, False),
        (ItemType.COSMOS_DB_DATABASE, True),
        (ItemType.USER_DATA_FUNCTION, True),
        (ItemType.GRAPH_QUERY_SET, True),
    ],
)

get_virtual_workspace_success_params = pytest.mark.parametrize(
    "virtual_workspace_type,expected_properties",
    [
        (VirtualWorkspaceType.DOMAIN, ["contributorsScope", "domainWorkspaces"]),
        (
            VirtualWorkspaceType.GATEWAY,
            ["type", "capacityId", "numberOfMemberGateways"],
        ),
    ],
)

set_item_metadata_success_params_complete = pytest.mark.parametrize(
    "metadata_to_set,should_upsert_to_cache",
    [
        ("description", False),
        ("displayName", True),
    ],
)

set_item_metadata_for_all_types_success_item_params = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DEPLOYMENT_PLAN,
        ItemType.DATA_PIPELINE,
        ItemType.ENVIRONMENT,
        ItemType.EVENTSTREAM,
        ItemType.KQL_DASHBOARD,
        ItemType.KQL_QUERYSET,
        ItemType.ML_EXPERIMENT,
        ItemType.NOTEBOOK,
        ItemType.REFLEX,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.USER_DATA_FUNCTION,
        ItemType.MAP,
        ItemType.DIGITAL_TWIN_BUILDER,
        ItemType.DIGITAL_TWIN_BUILDER_FLOW,
        ItemType.GRAPH_MODEL,
        ItemType.ONTOLOGY,
        ItemType.ANOMALY_DETECTOR,
        ItemType.APP_BACKEND,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        # ItemType.PLAN,
        ItemType.DATA_BUILD_TOOL_JOB,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

set_item_metadata_success_params = pytest.mark.parametrize(
    "metadata_to_set", ["description", "displayName"]
)

set_workspace_success_params = pytest.mark.parametrize(
    "metadata_to_set, input_value",
    [
        ("sparkSettings.automaticLog.enabled", "false"),
    ],
)

set_sparkpool_success_params = pytest.mark.parametrize(
    "metadata_to_set, input_value",
    [
        ("nodeSize", "Medium"),
        ("autoScale.enabled", "True"),
        ("autoScale.minNodeCount", "2"),
        ("autoScale.maxNodeCount", "5"),
        ("name", None),  # Use None to trigger generate_random_string
    ],
)

set_capacity_success_params = pytest.mark.parametrize(
    "query, input", [("sku.name", "F4")]
)

set_domain_success_params = pytest.mark.parametrize(
    "query, input", [("contributorsScope", "AdminsOnly")]
)

set_connection_metadata_success_params = pytest.mark.parametrize(
    "metadata_to_set,input_value",
    [
        ("privacyLevel", "Organizational"),
    ],
)

set_gateway_virtualNetwork_success_params = pytest.mark.parametrize(
    "query,input",
    [
        ("numberOfMemberGateways", "2"),
        ("inactivityMinutesBeforeSleep", "60"),
        ("displayName", None),  # Use None to trigger generate_random_string
    ],
)

set_folder_success_params = pytest.mark.parametrize(
    "query, input", [("displayName", "randomFolder")]
)
# Export command parametrizations
export_item_with_extension_parameters = pytest.mark.parametrize(
    "item_type,expected_file_extension",
    [
        (ItemType.DEPLOYMENT_PLAN, ".yml"),
        (ItemType.NOTEBOOK, ".ipynb"),
        (ItemType.SPARK_JOB_DEFINITION, ".json"),
        (ItemType.DATA_PIPELINE, ".json"),
        (ItemType.MIRRORED_DATABASE, ".json"),
        (ItemType.COSMOS_DB_DATABASE, ".json"),
        (ItemType.USER_DATA_FUNCTION, ".json"),
        (ItemType.GRAPH_QUERY_SET, ".json"),
        (ItemType.DIGITAL_TWIN_BUILDER, ".json"),
        (ItemType.DIGITAL_TWIN_BUILDER_FLOW, ".json"),
        (ItemType.MAP, ".json"),
        (ItemType.LAKEHOUSE, ".json"),
        (ItemType.GRAPH_MODEL, ".json"),
        (ItemType.ONTOLOGY, ".json"),
        (ItemType.ANOMALY_DETECTOR, ".json"),
        (ItemType.EVENT_SCHEMA_SET, ".json"),
        (ItemType.ORG_APP, ".json"),
        # (ItemType.PLAN, ".json"),
        (ItemType.DATA_BUILD_TOOL_JOB, ".json"),
        (ItemType.OPERATIONS_AGENT, ".json"),
    ],
)

export_item_types_parameters = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DEPLOYMENT_PLAN,
        ItemType.NOTEBOOK,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.DATA_PIPELINE,
        ItemType.MIRRORED_DATABASE,
        ItemType.REPORT,
        ItemType.SEMANTIC_MODEL,
        ItemType.KQL_DATABASE,
        ItemType.COSMOS_DB_DATABASE,
        ItemType.USER_DATA_FUNCTION,
        ItemType.GRAPH_QUERY_SET,
        ItemType.DIGITAL_TWIN_BUILDER,
        ItemType.DIGITAL_TWIN_BUILDER_FLOW,
        ItemType.MAP,
        ItemType.LAKEHOUSE,
        ItemType.ENVIRONMENT,
        ItemType.GRAPH_MODEL,
        ItemType.ONTOLOGY,
        ItemType.ANOMALY_DETECTOR,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        ItemType.DATA_BUILD_TOOL_JOB,
        # ItemType.PLAN,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

export_item_format_parameters = pytest.mark.parametrize(
    "item_type,export_format,expected_file_extensions,expected_folders",
    [
        (ItemType.NOTEBOOK, ".py", [".py"], []),
        (ItemType.NOTEBOOK, ".ipynb", [".ipynb"], []),
        (ItemType.SPARK_JOB_DEFINITION, "SparkJobDefinitionV1", [".json"], []),
        (ItemType.SPARK_JOB_DEFINITION, "SparkJobDefinitionV2", [".json"], []),
        (ItemType.SEMANTIC_MODEL, "TMDL", [".pbism"], ["definition"]),
        (ItemType.SEMANTIC_MODEL, "TMSL", [".pbism", ".bim"], []),
        pytest.param(
            ItemType.DEPLOYMENT_PLAN,
            "DeploymentPlanFormat",
            [".yml"],
            [],
            id="DeploymentPlan-DeploymentPlanFormat",
        ),
    ],
)

export_item_default_format_parameters = pytest.mark.parametrize(
    "item_type,expected_file_count",
    [
        (ItemType.DEPLOYMENT_PLAN, 2),
        (ItemType.NOTEBOOK, 2),  # Default format for notebook is ipynb
        (ItemType.SPARK_JOB_DEFINITION, 2),
        (ItemType.DATA_PIPELINE, 2),
        (ItemType.MIRRORED_DATABASE, 2),
        (ItemType.REPORT, 4),
        (ItemType.SEMANTIC_MODEL, 3),
        (ItemType.KQL_DATABASE, 3),
        (ItemType.COSMOS_DB_DATABASE, 2),
        (ItemType.USER_DATA_FUNCTION, 2),
        (ItemType.GRAPH_QUERY_SET, 2),
        (ItemType.DIGITAL_TWIN_BUILDER, 2),
        (ItemType.DIGITAL_TWIN_BUILDER_FLOW, 2),
        (ItemType.LAKEHOUSE, 4),
        (ItemType.ENVIRONMENT, 2),
        (ItemType.GRAPH_MODEL, 6),
        (ItemType.ONTOLOGY, 2),
        (ItemType.ANOMALY_DETECTOR, 2),
        (ItemType.EVENT_SCHEMA_SET, 2),
        (ItemType.ORG_APP, 2),
        (ItemType.DATA_BUILD_TOOL_JOB, 2),
        # (ItemType.PLAN, 2),
        (ItemType.DATA_AGENT, 2),
        (ItemType.OPERATIONS_AGENT, 2),
    ],
)

export_item_invalid_format_parameters = pytest.mark.parametrize(
    "item_type,invalid_format",
    [
        (ItemType.DEPLOYMENT_PLAN, ".txt"),
        (ItemType.NOTEBOOK, ".txt"),
        (ItemType.SPARK_JOB_DEFINITION, ".txt"),
        (ItemType.SEMANTIC_MODEL, ".txt"),
        (ItemType.DATA_PIPELINE, ".txt"),
        (ItemType.MIRRORED_DATABASE, ".txt"),
        (ItemType.COSMOS_DB_DATABASE, ".txt"),
        (ItemType.USER_DATA_FUNCTION, ".txt"),
        (ItemType.GRAPH_QUERY_SET, ".txt"),
        (ItemType.DIGITAL_TWIN_BUILDER, ".txt"),
        (ItemType.LAKEHOUSE, ".txt"),
        (ItemType.GRAPH_MODEL, ".txt"),
        (ItemType.ONTOLOGY, ".txt"),
        (ItemType.ANOMALY_DETECTOR, ".txt"),
        (ItemType.EVENT_SCHEMA_SET, ".txt"),
        (ItemType.ORG_APP, ".txt"),
        # (ItemType.PLAN, ".txt"),
        (ItemType.DATA_BUILD_TOOL_JOB, ".txt"),
        (ItemType.DATA_AGENT, ".txt"),
        (ItemType.OPERATIONS_AGENT, ".txt"),
    ],
)

# TODO: Fix capacity teardown issue CannotOverwriteExistingCassetteException & uncomment the item parameter
cp_virtual_workspace_item_failure_params = pytest.mark.parametrize(
    "virtual_workspace_type",
    [
        VirtualWorkspaceType.DOMAIN,
        # VirtualWorkspaceType.CAPACITY,
        VirtualWorkspaceType.GATEWAY,
    ],
)

cp_item_types_success_params = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DEPLOYMENT_PLAN,
        ItemType.DATA_PIPELINE,
        ItemType.KQL_DASHBOARD,
        ItemType.KQL_QUERYSET,
        ItemType.MIRRORED_DATABASE,
        ItemType.NOTEBOOK,
        ItemType.REFLEX,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.COSMOS_DB_DATABASE,
        ItemType.USER_DATA_FUNCTION,
        ItemType.ENVIRONMENT,
        # ItemType.DIGITAL_TWIN_BUILDER,
        # ItemType.DIGITAL_TWIN_BUILDER_FLOW,
        # ItemType.GRAPH_MODEL,
        # ItemType.ONTOLOGY,
        ItemType.ANOMALY_DETECTOR,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        # ItemType.PLAN,
        ItemType.DATA_BUILD_TOOL_JOB,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

cp_folder_item_types_success_params = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DEPLOYMENT_PLAN,
        ItemType.DATA_PIPELINE,
        ItemType.KQL_DASHBOARD,
        ItemType.KQL_QUERYSET,
        ItemType.MIRRORED_DATABASE,
        ItemType.NOTEBOOK,
        ItemType.REFLEX,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.COSMOS_DB_DATABASE,
        ItemType.USER_DATA_FUNCTION,
        ItemType.ENVIRONMENT,
        # ItemType.GRAPH_MODEL,
        # ItemType.ONTOLOGY,
        ItemType.ANOMALY_DETECTOR,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        # ItemType.PLAN,
        ItemType.DATA_BUILD_TOOL_JOB,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

assign_entity_item_not_supported_failure_parameters = pytest.mark.parametrize(
    "entity_type,factory_key,path_template",
    [
        (VirtualWorkspaceType.CAPACITY, "test_data", "/.capacities/{}.Capacity"),
        (VirtualWorkspaceType.DOMAIN, "virtual_workspace_item_factory", "{}.full_path"),
    ],
)

command_ls_parameters = pytest.mark.parametrize("command", ["ls", "dir"])

ls_item_folders_success_params = pytest.mark.parametrize(
    "item_type, expected_folders",
    [
        (ItemType.LAKEHOUSE, ["Files", "Tables", "TableMaintenance"]),
        (ItemType.COSMOS_DB_DATABASE, ["Files", "Tables", "Code", "Audit"]),
        (ItemType.LAKEHOUSE, ["Files", "Tables", "TableMaintenance"]),
        (ItemType.WAREHOUSE, ["Files", "Tables"]),
        (ItemType.SPARK_JOB_DEFINITION, ["Libs", "Main", "Snapshots"]),
        (ItemType.KQL_DATABASE, ["Tables", "Shortcut"]),
        (ItemType.SQL_DATABASE, ["Tables", "Files", "Code"]),
    ],
)

ls_folder_content_success_params = pytest.mark.parametrize(
    "item_type",
    [
        ItemType.DEPLOYMENT_PLAN,
        ItemType.DATA_PIPELINE,
        ItemType.ENVIRONMENT,
        ItemType.EVENTHOUSE,
        ItemType.EVENTSTREAM,
        ItemType.KQL_DASHBOARD,
        ItemType.KQL_QUERYSET,
        ItemType.LAKEHOUSE,
        ItemType.ML_EXPERIMENT,
        ItemType.ML_MODEL,
        ItemType.MIRRORED_DATABASE,
        ItemType.NOTEBOOK,
        ItemType.REFLEX,
        ItemType.GRAPHQLAPI,
        ItemType.SQL_DATABASE,
        ItemType.SEMANTIC_MODEL,
        ItemType.SPARK_JOB_DEFINITION,
        ItemType.WAREHOUSE,
        ItemType.COPYJOB,
        ItemType.COSMOS_DB_DATABASE,
        ItemType.USER_DATA_FUNCTION,
        ItemType.GRAPH_QUERY_SET,
        # ItemType.GRAPH_MODEL,
        # ItemType.ONTOLOGY,
        ItemType.ANOMALY_DETECTOR,
        ItemType.APP_BACKEND,
        ItemType.EVENT_SCHEMA_SET,
        ItemType.ORG_APP,
        # ItemType.PLAN,
        ItemType.DATA_BUILD_TOOL_JOB,
        ItemType.DATA_AGENT,
        ItemType.OPERATIONS_AGENT,
    ],
)

ONELAKE_FOLDER_PARAMS = [
    (ItemType.LAKEHOUSE, "Files", True),
    (ItemType.LAKEHOUSE, "Tables", True),
    (ItemType.WAREHOUSE, "Files", False),
    (ItemType.WAREHOUSE, "Tables", True),
    (ItemType.SEMANTIC_MODEL, "Tables", False),
    (ItemType.SPARK_JOB_DEFINITION, "Libs", True),
    (ItemType.SPARK_JOB_DEFINITION, "Main", True),
    (ItemType.KQL_DATABASE, "Tables", True),
    (ItemType.SQL_DATABASE, "Tables", True),
    (ItemType.SQL_DATABASE, "Files", True),
    (ItemType.MIRRORED_DATABASE, "Tables", True),
    (ItemType.MIRRORED_DATABASE, "Files", True),
]

exists_onelake_parameters = pytest.mark.parametrize(
    "item_type,folder_name,created_by_default", ONELAKE_FOLDER_PARAMS
)

FILTER_HEADERS = [
    "authorization",
    "client-request-id",
    "retry-after",
    "x-ms-client-request-id",
    "x-ms-correlation-request-id",
    "x-ms-ratelimit-remaining-subscription-reads",
    "x-ms-request-id",
    "x-ms-routing-request-id",
    "x-ms-gateway-service-instanceid",
    "x-ms-ratelimit-remaining-tenant-reads",
    "x-ms-served-by",
    "x-ms-authorization-auxiliary",
]

unassign_failure_params = pytest.mark.parametrize(
    "entity_type,factory_key,path_template",
    [
        (VirtualWorkspaceType.CAPACITY, "test_data", "/.capacities/{}.Capacity"),
        (VirtualWorkspaceType.DOMAIN, "virtual_workspace_item_factory", None),
    ],
)


def pytest_addoption(parser):
    parser.addoption(
        "--record",
        action="store_true",
        default=False,
        help="Run tests in live mode (recording of cassettes).",
    )


@pytest.fixture(scope="session")
def cli_executor() -> CLIExecutor:
    return CLIExecutor()


@pytest.fixture(scope="session")
def vcr_mode(request):
    return "all" if request.config.getoption("--record") else "none"


@pytest.fixture(scope="class")
def vcr_instance(vcr_mode, request):
    """
    A pytest fixture to create a VCR instance.
    Automatically places cassettes in a directory named after the parent folder of the test file.
    """
    # Determine the test file's parent folder name
    test_file = request.fspath
    parent_folder = os.path.basename(os.path.dirname(test_file))

    # Construct the cassette library directory path
    test_file_name = os.path.splitext(os.path.basename(test_file))[0]
    cassette_library_dir = os.path.join(
        os.path.dirname(__file__), "recordings", parent_folder, test_file_name
    )

    # Ensure the directory exists
    os.makedirs(cassette_library_dir, exist_ok=True)

    # Create and return the VCR instance
    vcr_instance = vcr.VCR(
        cassette_library_dir=cassette_library_dir,
        record_mode=vcr_mode,
        filter_headers=FILTER_HEADERS,
        before_record_request=process_request,
        before_record_response=process_response,
        path_transformer=vcr.VCR.ensure_suffix(".yaml"),
        match_on=["method", "fabric_uri", "json_body"],
        ignore_hosts=["login.microsoftonline.com", "pypi.org"],
    )

    set_vcr_mode_env(vcr_mode)

    vcr_instance.register_matcher("fabric_uri", _fabric_uri_matcher)
    vcr_instance.register_matcher("json_body", _json_body_matcher)

    return vcr_instance


@pytest.fixture(autouse=True)
def vcr_cassette(vcr_instance, cassette_name):
    cassette_name = f"{cassette_name}.yaml"
    delete_cassette_if_record_mode_all(vcr_instance, cassette_name)

    with vcr_instance.use_cassette(cassette_name):
        yield


@pytest.fixture()
def cassette_name(request):
    """Fixture to provide the current test's cassette name."""
    cassette_name = request.node.name
    return cassette_name


def _fabric_uri_matcher(r1, r2):
    assert normalize_fabric_operation_uri(r1.uri) == normalize_fabric_operation_uri(
        r2.uri
    )


def _json_body_matcher(r1, r2):
    assert r1.method == r2.method and normalize_fabric_operation_uri(
        r1.uri
    ) == normalize_fabric_operation_uri(r2.uri)

    body1 = r1.body or b""
    body2 = r2.body or b""

    content_type = r1.headers.get("Content-Type")

    if "multipart/form-data" in content_type:
        # Compare if the filenames are the same
        filename1 = body1.split(b"filename=")[1].split(b"\r\n")[0]
        filename2 = body2.split(b"filename=")[1].split(b"\r\n")[0]
        assert filename1 == filename2
        return

    if "application/octet-stream" in content_type:
        # For octet-stream, we compare the raw bytes directly
        assert body1 == body2, "Raw body mismatch!\nGot: {body1}\nExpected: {body2}"
        return

    try:
        b1 = json.loads(body1.decode("utf-8")) if body1 else {}
        b2 = json.loads(body2.decode("utf-8")) if body2 else {}
    except json.JSONDecodeError:
        assert body1 == body2, "Raw body mismatch!\nGot: {b1}\nExpected: {b2}"
        return

    # Sorting the “parts” list ensures both requests have their parts
    # in the same order before comparing. JSON treats list order as
    # significant, so normalizing the parts prevents false mismatches
    # when the items are the same but appear in different orders.
    b1_definition = b1.get("definition", {})
    b2_definition = b2.get("definition", {})
    if isinstance(b1_definition, dict) and isinstance(b2_definition, dict):
        for definition_obj in (b1_definition, b2_definition):
            if definition_obj.get("parts") and isinstance(
                definition_obj["parts"], list
            ):
                definition_obj["parts"].sort(key=lambda x: x.get("path", ""))

    assert b1 == b2, f"JSON body mismatch!\nGot: {b1}\nExpected: {b2}"


@pytest.fixture(autouse=True)
def set_test_user_agent(monkeypatch):
    original_request = requests.Session.request

    def patched_request(self, method, url, *args, **kwargs):
        headers = kwargs.get("headers", {})
        headers["User-Agent"] = (
            f"{fab_constant.API_USER_AGENT_TEST}/{fab_constant.FAB_VERSION}"
        )
        kwargs["headers"] = headers

        # Handle json parameter when it's a string (fix for fabric_cicd compatibility)
        json_param = kwargs.get("json")
        if isinstance(json_param, str) and json_param.strip().startswith(("{", "[")):
            try:
                import json

                kwargs["json"] = json.loads(json_param)
            except json.JSONDecodeError:
                # If parsing fails, leave it as-is
                pass

        # Call the original request method with updated headers
        return original_request(self, method, url, *args, **kwargs)

    # Monkeypatch the Session.request method
    monkeypatch.setattr(requests.Session, "request", patched_request)


@pytest.fixture(scope="session")
def test_data(vcr_mode) -> StaticTestData:
    """
    Fixture to get the StaticTestsData according to current test running mode.
    Running in playback mode will return StaticTestData with predefined mock data,
    while running in recording mode will return StaticTestData with preconfigured values for live mode.
    """
    return get_mock_data() if vcr_mode == "none" else get_static_data()


@pytest.fixture()
def assert_fabric_cli_error(mock_fab_ui_print_error):
    """
    Fixture to assert that a FabricCLIError is raised with the expected error code and message.
    Automatically includes mock_fab_ui_print_error.
    """

    def _assert_fabric_cli_error(expected_error_code: str, expected_message=None):
        """
        Assert that a FabricCLIError was raised with the expected error code and message.

        Args:
            expected_error_code (str): The expected error code
            expected_message (str, optional): The expected error message. Can be exact match or regex pattern.
        """
        mock_fab_ui_print_error.assert_called()
        error_call = mock_fab_ui_print_error.mock_calls[0]
        assert isinstance(error_call.args[0], FabricCLIError)
        assert error_call.args[0].status_code == expected_error_code
        assert (
            error_call.args[0].message != None
        ), "expected error message to not be None"
        if expected_message is not None:
            assert expected_message in error_call.args[0].message

    return _assert_fabric_cli_error


#################### Setup and Teardown Fixtures ####################


@pytest.fixture(scope="class")
def workspace(vcr_instance, test_data):
    state_config.set_config(fab_constant.FAB_CACHE_ENABLED, "false")
    cassette_name = "class_setup.yaml"
    delete_cassette_if_record_mode_all(vcr_instance, cassette_name)

    with vcr_instance.use_cassette(cassette_name):
        display_name = generate_random_string(
            vcr_instance,
            cassette_name,
            prefix="fabriccli_WorkspacePerTestclass_",
            type="workspace",
        )
        workspace_name = f"{display_name}.Workspace"
        workspace_path = f"/{workspace_name}"

        mkdir(workspace_path, params=[f"capacityName={test_data.capacity.name}"])
        yield EntityMetadata(display_name, workspace_name, workspace_path)
        rm(workspace_path)


@pytest.fixture
def item_factory(vcr_instance, cassette_name, workspace):
    # Keep track of all items created during this test
    created_items = []

    def _create_item(
        type: ItemType,
        path=workspace.full_path,
        content_path=None,
        should_clean=True,
        custom_name=None,
        description=None,
    ):
        """
        Actually creates the item resource and returns an EntityMetadata object.

        Args:
            type: The Fabric item type to create.
            path: Parent workspace/folder path (defaults to the test workspace).
            content_path: Optional local path to import content from instead of mkdir.
            should_clean: Whether to delete the item during fixture teardown.
            custom_name: Optional fixed display name; a random name is generated when omitted.
            description: Optional description string passed as a ``description`` param to mkdir.
        """
        # Use custom name if provided, otherwise generate random name
        if custom_name:
            generated_name = custom_name
        else:
            # Use the test's specific recording file
            generated_name = generate_random_string(vcr_instance, cassette_name)

        item_name = f"{generated_name}.{type}"
        item_path = cli_path_join(path, item_name)

        if content_path:
            import_cmd(item_path, content_path)
        else:
            params = [f"description={description}"] if description else None
            mkdir(item_path, params=params)

        # Build the metadata for the created resource
        metadata = EntityMetadata(generated_name, item_name, item_path)
        if should_clean:
            created_items.append(metadata)
        return metadata

    yield _create_item

    # Remove all items in inverse order of creation to avoid dependencies
    for metadata in reversed(created_items):
        rm(metadata.full_path)


@pytest.fixture
def folder_factory(vcr_instance, cassette_name, workspace):
    # Keep track of all folders created during this test
    current_config = state_config.get_config(fab_constant.FAB_FOLDER_LISTING_ENABLED)
    state_config.set_config(fab_constant.FAB_FOLDER_LISTING_ENABLED, "true")
    created_folders = []

    def _create_folder(
        path=workspace.full_path,
        should_clean=True,
    ) -> EntityMetadata:
        """
        Actually creates the folder resource and returns an EntityMetadata object.
        """
        # Use the test's specific recording file
        generated_name = generate_random_string(vcr_instance, cassette_name)
        folder_name = f"{generated_name}.Folder"
        folder_path = cli_path_join(path, folder_name)

        mkdir(folder_path)

        # Build the metadata for the created resource
        metadata = EntityMetadata(generated_name, folder_name, folder_path)
        if should_clean:
            created_folders.append(metadata)
        return metadata

    yield _create_folder

    # Remove all folders in inverse order of creation to avoid dependencies
    for metadata in reversed(created_folders):
        rm(metadata.full_path)

    state_config.set_config(fab_constant.FAB_FOLDER_LISTING_ENABLED, current_config)


@pytest.fixture
def virtual_item_factory(
    vcr_instance,
    cassette_name,
    workspace,
    item_factory,
    mock_print_done,
    test_data: StaticTestData,
):
    # Keep track of all virtual items created during this test
    created_virtual_items = []

    def _create_virtual_item(
        type: VirtualItemContainerType,
        workspace_path=workspace.full_path,
        params=None,
        should_clean=True,
    ):
        """
        Actually creates the virtual item resource and returns an EntityMetadata object.
        """
        generated_name = generate_random_string(vcr_instance, cassette_name)
        virtual_item_name = f"{generated_name}.{str(VICMap[type])}"
        virtual_item_path = cli_path_join(workspace_path, str(type), virtual_item_name)

        match type:

            case VirtualItemContainerType.EXTERNAL_DATA_SHARE:
                lakehouse = item_factory(ItemType.LAKEHOUSE)

                if params is None:
                    params = f"paths=[Files/images/taxi_zone_map_bronx.jpg],recipient.userPrincipalName=lisa@fabrikam.com,recipient.tenantId=c51dc03f-268a-4da0-a879-25f24947ab8b,item={lakehouse.full_path}"
                mkdir(virtual_item_path, params)

                # Get eds_name from print:
                created_print = mock_print_done.call_args[0][0]
                match = re.search(r"'(.*?)'", created_print)
                if match:
                    eds_long_name = match.group(1)
                else:
                    raise Exception(
                        "Unexpected error: could not find external data share name in print output"
                    )
                parts = eds_long_name.split(".")

                # Override name and path to contain actual name
                generated_name = ".".join(parts[:2])
                virtual_item_name = f"{generated_name}.{str(VICMap[type])}"
                virtual_item_path = cli_path_join(
                    workspace.full_path,
                    str(type),
                    virtual_item_name,
                )

            case VirtualItemContainerType.MANAGED_PRIVATE_ENDPOINT:
                if params is None:
                    subscription_id = test_data.azure_subscription_id
                    resource_group = test_data.azure_resource_group
                    sql_server = test_data.sql_server.server
                    params = f"targetPrivateLinkResourceId=/subscriptions/{subscription_id}/resourceGroups/{resource_group}/providers/Microsoft.Sql/servers/{sql_server},targetSubresourceType=sqlServer"
                mkdir(virtual_item_path, params)

            case VirtualItemContainerType.MANAGED_IDENTITY:
                generated_name = workspace.display_name
                virtual_item_name = f"{generated_name}.{str(VICMap[type])}"
                virtual_item_path = cli_path_join(
                    workspace.full_path,
                    str(type),
                    virtual_item_name,
                )
                mkdir(virtual_item_path, params)

            case _:
                mkdir(virtual_item_path, params)

        # Build the metadata for the created resource
        metadata = EntityMetadata(generated_name, virtual_item_name, virtual_item_path)
        if should_clean:
            created_virtual_items.append(metadata)
        return metadata

    yield _create_virtual_item

    # Teardown: remove everything we created during the test
    for metadata in created_virtual_items:
        rm(metadata.full_path)


@pytest.fixture
def workspace_factory(vcr_instance, cassette_name, test_data: StaticTestData):
    # Keep track of all workspaces created during this test
    created_workspaces = []

    def _create_workspace(special_character=None):
        """
        Actually creates the workspace resource and returns an EntityMetadata object.
        """
        # Use the test's specific recording file
        generated_name = generate_random_string(vcr_instance, cassette_name)
        if special_character:
            generated_name = update_generated_name_with_special_character(
                vcr_instance, generated_name, special_character
            )
        workspace_name = f"{generated_name}.Workspace"
        workspace_path = f"/{workspace_name}"

        mkdir(workspace_path, params=[f"capacityName={test_data.capacity.name}"])

        # Build the metadata for the created resource
        metadata = EntityMetadata(generated_name, workspace_name, workspace_path)
        created_workspaces.append(metadata)
        return metadata

    yield _create_workspace

    # Teardown: remove everything we created during the test
    for metadata in created_workspaces:
        rm(metadata.full_path)


@pytest.fixture
def virtual_workspace_item_factory(
    vcr_instance,
    cassette_name,
    test_data: StaticTestData,
):
    # Keep track of all workspaces created during this test
    created_virtual_workspace_items = []

    def _create_virtual_workspace_item(type: VirtualWorkspaceType):
        """
        Actually creates the workspace virtual item resource and returns an EntityMetadata object.
        """
        # Use the test's specific recording file
        generated_name = generate_random_string(vcr_instance, cassette_name)
        virtual_workspace_name = f"{generated_name}.{str(VWIMap[type])}"
        virtual_workspace_item_path = cli_path_join(
            f"/{str(type)}", virtual_workspace_name
        )
        params = None

        match type:
            case VirtualWorkspaceType.CONNECTION:
                params = [
                    f"connectionDetails.type=SQL,connectionDetails.parameters.server={test_data.sql_server.server}.database.windows.net,connectionDetails.parameters.database={test_data.sql_server.database},credentialDetails.type=Basic,credentialDetails.username={test_data.credential_details.username},credentialDetails.password={test_data.credential_details.password}"
                ]
            case VirtualWorkspaceType.GATEWAY:
                params = [
                    f"capacity={test_data.capacity.name},virtualNetworkName={test_data.vnet.name},subnetName={test_data.vnet.subnet}"
                ]

        mkdir(virtual_workspace_item_path, params=params)

        # Build the metadata for the created resource
        metadata = EntityMetadata(
            generated_name, virtual_workspace_name, virtual_workspace_item_path
        )
        created_virtual_workspace_items.append(metadata)
        return metadata

    yield _create_virtual_workspace_item

    # Teardown: remove everything we created during the test
    for metadata in created_virtual_workspace_items:
        rm(metadata.full_path)


def mkdir(element_full_path, params=None):
    state_config.set_config(fab_constant.FAB_CACHE_ENABLED, "false")
    args = argparse.Namespace(
        command="mkdir",
        command_path="mkdir",
        path=element_full_path,
        params=params if params else ["run=true"],
        output_format="text",
    )

    context = handle_context.get_command_context(args.path, False)
    fab_fs_mkdir.exec_command(args, context)


def rm(element_full_path):
    state_config.set_config(fab_constant.FAB_CACHE_ENABLED, "false")
    args = argparse.Namespace(
        command="rm",
        command_path="rm",
        path=element_full_path,
        force=True,
        output_format="text",
    )

    context = handle_context.get_command_context(args.path)
    fab_fs_rm.exec_command(args, context)


def clean_plan_item_companion_items(workspace):
    companion_item = cli_path_join(workspace.full_path, "__fabric_plan_sys.SQLDatabase")
    rm(companion_item)
    time.sleep(20)


def import_cmd(element_full_path, content_path, format=None):
    state_config.set_config(fab_constant.FAB_CACHE_ENABLED, "false")
    args = argparse.Namespace(
        command="import",
        command_path="import",
        path=element_full_path,
        input=content_path,
        force=True,
        format=format,
    )

    context = handle_context.get_command_context(args.path, raise_error=False)
    fab_fs_import.exec_command(args, context)


def delete_cassette_if_record_mode_all(vcr_instance, cassette_name):
    """
    Deletes the cassette file if `record_mode` is set to 'all'.

    :param vcr_instance: The VCR instance being used.
    :param cassette_name: The name of the cassette file.
    """
    if vcr_instance.record_mode == "all":
        cassette_path = os.path.join(vcr_instance.cassette_library_dir, cassette_name)
        if os.path.exists(cassette_path):
            os.remove(cassette_path)


# region mock fixtures
@pytest.fixture
def monitoring_item() -> Item:
    """Provide a Monitoring item for HTTP-mocked command tests without live setup."""
    workspace = Workspace(
        "ws",
        "11111111-1111-1111-1111-111111111111",
        Tenant("tenant", "00000000-0000-0000-0000-000000000000"),
        "Workspace",
    )
    return Item(
        "monitor",
        "22222222-2222-2222-2222-222222222222",
        workspace,
        "Monitoring",
    )


@pytest.fixture(autouse=True)
def setup_default_format(mock_fab_set_state_config):
    mock_fab_set_state_config(fab_constant.FAB_OUTPUT_FORMAT, "text")


@pytest.fixture(autouse=True)
def disable_cache():
    state_config.set_config(fab_constant.FAB_CACHE_ENABLED, "false")


@pytest.fixture(autouse=True, scope="class")
def disable_debug():
    state_config.set_config(fab_constant.FAB_DEBUG_ENABLED, "false")


@pytest.fixture
def mock_print_done():
    with patch("fabric_cli.utils.fab_ui.print_done") as mock:
        yield mock


@pytest.fixture()
def mock_print_grey():
    with patch("fabric_cli.utils.fab_ui.print_grey") as mock:
        yield mock


@pytest.fixture
def mock_fab_ui_print_error():
    with patch("fabric_cli.utils.fab_ui.print_output_error") as mock:
        yield mock


@pytest.fixture
def mock_fab_logger_log_warning():
    with patch("fabric_cli.core.fab_logger.log_warning") as mock:
        yield mock


@pytest.fixture(scope="class", autouse=True)
def mock_get_access_token(vcr_mode):
    if vcr_mode == "none":
        fab_auth_instance = FabAuth()  # Singleton

        # Mock JWT token in proper format for fabric-cicd library validation
        # This is a minimal valid JWT structure: header.payload.signature
        mock_jwt_token = (
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
            "eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6Im1vY2tfdXNlciIsImV4cCI6OTk5OTk5OTk5OX0."
            "mock_signature"
        )

        # Mock acquire_token since both get_access_token() and MSAL bridge use it
        mock_msal_result = {
            "access_token": mock_jwt_token,
            "expires_on": "9999999999",  # Far future timestamp
            "expires_in": 3600,
        }

        with patch.object(
            fab_auth_instance, "acquire_token", return_value=mock_msal_result
        ) as mock:
            yield mock
    else:
        yield


@pytest.fixture(autouse=True)
def mock_get_token_claims(request, vcr_mode):
    # Use a marker "custom_upn" from the test node to override the default.
    marker = request.node.get_closest_marker("token_claims")
    token_claims = marker.args[0] if marker else "some claim"

    def fake_get_token_claims(scope, claim_names):
        return token_claims

    fab_auth_instance = FabAuth()  # Singleton
    with patch.object(
        fab_auth_instance, "get_token_claims", side_effect=fake_get_token_claims
    ) as mock:
        yield mock


@pytest.fixture(scope="class", autouse=True)
def mock_time_sleep(vcr_mode):
    """
    This fixture intercepts time.sleep calls to skip real delays when running in playback mode (vcr_mode="none"),
    thereby avoiding redundant exponential waits for long-running operations and improving test execution speed.
    """
    if vcr_mode == "none":
        with patch("time.sleep", return_value="None"):
            yield
    else:
        yield


# endregion


# region test util fixtures
@pytest.fixture
def setup_config_values_for_capacity(test_data: StaticTestData):
    # Store existing values
    fab_default_az_subscription_id = state_config.get_config(
        fab_constant.FAB_DEFAULT_AZ_SUBSCRIPTION_ID
    )
    fab_default_az_resource_group = state_config.get_config(
        fab_constant.FAB_DEFAULT_AZ_RESOURCE_GROUP
    )
    fab_default_az_location = state_config.get_config(
        fab_constant.FAB_DEFAULT_AZ_LOCATION
    )
    fab_default_az_admin = state_config.get_config(fab_constant.FAB_DEFAULT_AZ_ADMIN)

    # Setup new values
    state_config.set_config(
        fab_constant.FAB_DEFAULT_AZ_SUBSCRIPTION_ID,
        test_data.azure_subscription_id,
    )
    state_config.set_config(
        fab_constant.FAB_DEFAULT_AZ_RESOURCE_GROUP,
        test_data.azure_resource_group,
    )
    state_config.set_config(
        fab_constant.FAB_DEFAULT_AZ_LOCATION, test_data.azure_location
    )
    state_config.set_config(fab_constant.FAB_DEFAULT_AZ_ADMIN, test_data.admin.upn)

    yield

    # Reset values
    state_config.set_config(
        fab_constant.FAB_DEFAULT_AZ_SUBSCRIPTION_ID, fab_default_az_subscription_id
    )
    state_config.set_config(
        fab_constant.FAB_DEFAULT_AZ_RESOURCE_GROUP, fab_default_az_resource_group
    )
    state_config.set_config(
        fab_constant.FAB_DEFAULT_AZ_LOCATION, fab_default_az_location
    )
    state_config.set_config(fab_constant.FAB_DEFAULT_AZ_ADMIN, fab_default_az_admin)


def _create_config_file(
    tmp_path,
    *,
    workspace_name,
    repository_dir,
    item_types=[ItemType.NOTEBOOK.value],
    target_env=None,
    parameter_file=None,
    config_name="config.yml",
):
    """Helper function for creating deploy configuration files with specified parameters.

    Args:
        tmp_path: Temporary path for file creation
        workspace_name: Name of the workspace
        repository_dir: Path to the repository directory
        item_types: List of item types in scope (defaults to [ItemType.NOTEBOOK.value])
        target_env: Target environment name (if None, workspace_name is used directly)
        parameter_file: Path to parameter file (optional)
        config_name: Name of the config file to create

    Returns:
        Path to the created configuration file
    """
    config_path = tmp_path / config_name

    config_data = {
        "core": {
            "workspace": {target_env: workspace_name} if target_env else workspace_name,
            "repository_directory": str(repository_dir),
            "item_types_in_scope": item_types,
        },
        "publish": {"skip": {target_env: False} if target_env else False},
    }

    if parameter_file:
        config_data["core"]["parameter"] = str(parameter_file)

    import yaml

    with open(config_path, "w") as f:
        yaml.dump(config_data, f, default_flow_style=False)

    return config_path


@pytest.fixture
def deploy_setup_factory(tmp_path, cli_executor, item_factory, workspace):
    """Factory for setting up complete deploy scenarios with items, config files, and repositories."""

    def _factory(
        *,
        target_env="dev",
        item_types=[ItemType.NOTEBOOK],
        parameter_file=None,
        path_override=None,
    ):
        """Create a complete deploy scenario with items, repository, and config file.

        Args:
            item_type: Type of item to create (backwards compatibility, deprecated)
            target_env: Target environment name
            item_types: List of item type strings for config and creation
            parameter_file: Path to parameter file (optional)
            path_override: Path to override the default repository directory (optional)
        Returns:
            Path to the created configuration file
        """
        from fabric_cli.core.fab_types import ItemType

        path = Path(path_override) if path_override else tmp_path
        repository_dir = path / "repo"
        repository_dir.mkdir(parents=True, exist_ok=True)

        for item_type in item_types:
            item = item_factory(item_type, description="Created by fab-test")
            cli_executor.exec_command(
                f"export {item.full_path} --output {str(repository_dir)} {('--format .py' if item_type == ItemType.NOTEBOOK else '')} --force"
            )

        return _create_config_file(
            tmp_path,
            workspace_name=workspace.display_name,
            repository_dir=repository_dir,
            item_types=[item_type.value for item_type in item_types],
            target_env=target_env,
            parameter_file=parameter_file,
        )

    return _factory


# endregion
