# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import json
import uuid
from argparse import Namespace
from unittest.mock import call, patch

import pytest
from requests.structures import CaseInsensitiveDict

from fabric_cli.client.fab_api_client import (
    _fetch_operation_result,
    _get_host_app,
    _handle_fab_long_running_op,
    _poll_operation,
    _transform_workspace_url_for_private_link_if_needed,
    do_request,
)
from fabric_cli.client.fab_api_types import ApiResponse
from fabric_cli.core import fab_constant
from fabric_cli.core.fab_auth import FabAuth
from fabric_cli.core.fab_exceptions import FabricAPIError, FabricCLIError
from fabric_cli.errors import ErrorMessages
from tests.test_commands.utils import normalize_fabric_operation_uri


def test_fabric_polls_use_heuristic_then_latest_retry_after_success() -> None:
    original = ApiResponse(202, "", b"", CaseInsensitiveDict({"Retry-After": "30"}))
    responses = [
        ApiResponse(
            200,
            json.dumps({"status": status}),
            b"",
            CaseInsensitiveDict({"Retry-After": retry_after}),
        )
        for status, retry_after in [
            ("Running", "40"),
            ("Running", "50"),
            ("Running", "17"),
            ("Running", "5"),
            ("Succeeded", "60"),
        ]
    ]
    # One-second requests leave 4 and 12 seconds to reach the next poll targets.
    with (
        patch(
            "fabric_cli.client.fab_api_client.time.monotonic",
            side_effect=[0, 0, 3, 8],
        ),
        patch("fabric_cli.client.fab_api_client.time.sleep") as sleep,
        patch(
            "fabric_cli.client.fab_api_client.do_request", side_effect=responses
        ) as request,
        patch("fabric_cli.client.fab_api_client.fab_logger.log_progress"),
    ):
        result = _poll_operation(
            "fabric",
            "operations/test-operation",
            original,
            fab_constant.SCOPE_FABRIC_DEFAULT,
            check_status=True,
        )

    assert result is original
    assert result.status_code == 200
    assert request.call_count == 5
    assert sleep.call_args_list == [call(2), call(4), call(12), call(17), call(5)]


def test_azure_polls_use_latest_retry_after_without_heuristic_success() -> None:
    original = ApiResponse(202, "", b"", CaseInsensitiveDict({"Retry-After": "20"}))
    responses = [
        ApiResponse(status, "", b"", CaseInsensitiveDict({"Retry-After": retry_after}))
        for status, retry_after in [(202, "8"), (201, "6"), (200, "4")]
    ]
    with (
        patch("fabric_cli.client.fab_api_client.time.monotonic", return_value=0),
        patch("fabric_cli.client.fab_api_client.time.sleep") as sleep,
        patch(
            "fabric_cli.client.fab_api_client.do_request", side_effect=responses
        ) as request,
    ):
        result = _poll_operation(
            "azure",
            "operation",
            original,
            fab_constant.SCOPE_AZURE_DEFAULT,
            check_status=False,
        )

    assert result is original
    assert result.status_code == 200
    assert request.call_count == 3
    assert sleep.call_args_list == [call(20), call(8), call(6)]


@pytest.mark.parametrize("private_link_enabled_config_value", [True, "True", "true"])
def test_transform_workspace_url_success(
    mock_fab_set_state_config, private_link_enabled_config_value
):
    """Test successful transformation of workspace URL"""
    workspace_id = str(uuid.uuid4())
    workspace_id_clean = workspace_id.replace("-", "")
    uri = f"workspaces/{workspace_id}/items"
    url = f"api.fabric.mock-test.com"

    mock_fab_set_state_config(
        fab_constant.FAB_WS_PRIVATE_LINKS_ENABLED, private_link_enabled_config_value
    )

    result = _transform_workspace_url_for_private_link_if_needed(url, uri)

    expected = (
        f"{workspace_id_clean}.z{workspace_id_clean[:2]}.w.api.fabric.mock-test.com"
    )
    assert result == expected


@pytest.mark.parametrize(
    "private_link_enabled_config_value", [False, None, "", "false"]
)
def test_transform_workspace_url_disabled_feature_success(
    mock_fab_set_state_config, private_link_enabled_config_value
):
    """Test that transformation is skipped when feature is disabled"""
    workspace_id = str(uuid.uuid4())
    uri = f"workspaces/{workspace_id}/items"
    url = f"api.fabric.mock-test.com"

    mock_fab_set_state_config(
        fab_constant.FAB_WS_PRIVATE_LINKS_ENABLED, private_link_enabled_config_value
    )
    result = _transform_workspace_url_for_private_link_if_needed(url, uri)

    assert result == url


def test_transform_workspace_url_admin_api_skipped_success(setup_default_private_links):
    """Test that admin APIs are skipped"""
    workspace_id = str(uuid.uuid4())
    uri = f"aDMin/workspaces/{workspace_id}/items"
    url = f"api.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(url, uri)
    assert result == url  # Should return original URL unchanged


def test_transform_workspace_url_no_workspace_id_success(setup_default_private_links):
    """Test that URLs without workspace ID are not transformed"""
    uri = "v1/items/list"
    url = f"api.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(url, uri)
    assert result == url  # Should return original URL unchanged


def test_should_not_transform_workspace_url_when_invalid_workspace_id_format_success(
    setup_default_private_links,
):
    """Test that URLs with invalid workspace ID format are not transformed"""
    uri = "v1/workspaces/invalid-id/items"
    url = f"api.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(url, uri)
    assert result == url  # Should return original URL unchanged


def test_transform_workspace_url_case_insensitive_success(setup_default_private_links):
    """Test that workspace ID matching is case insensitive"""
    workspace_id = str(uuid.uuid4()).upper()
    workspace_id_clean = workspace_id.replace("-", "")
    uri = f"V1/WORKSPACES/{workspace_id}/ITEMS"
    url = f"api.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(url, uri)
    expected = (
        f"{workspace_id_clean}.z{workspace_id_clean[:2]}.w.api.fabric.mock-test.com"
    )
    assert result == expected


def test_transform_workspace_url_different_region_codes_success(
    setup_default_private_links,
):
    """Test transformation with different region codes (first 2 chars of workspace ID)"""
    test_cases = [
        (f"AB{str(uuid.uuid4())[2:]}", "zAB"),
        (f"12{str(uuid.uuid4())[2:]}", "z12"),
        (f"cd{str(uuid.uuid4())[2:]}", "zcd"),
        (f"99{str(uuid.uuid4())[2:]}", "z99"),
    ]

    for workspace_id, expected_suffix in test_cases:
        workspace_id_clean = workspace_id.replace("-", "")
        uri = f"v1/workspaces/{workspace_id}/items"
        url = f"api.fabric.mock-test.com"

        result = _transform_workspace_url_for_private_link_if_needed(url, uri)

        expected = f"{workspace_id_clean}.{expected_suffix}.w.api.fabric.mock-test.com"
        assert result == expected, f"Failed for workspace_id: {workspace_id}"


def test_transform_workspace_url_complex_path_success(setup_default_private_links):
    """Test transformation with complex URI path"""
    workspace_id = str(uuid.uuid4())
    workspace_id_clean = workspace_id.replace("-", "")
    uri = f"v1/workspaces/{workspace_id}/items/456/definitions/789"
    url = f"api.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(url, uri)

    expected = (
        f"{workspace_id_clean}.z{workspace_id_clean[:2]}.w.api.fabric.mock-test.com"
    )
    assert result == expected


# OneLake-specific tests for private link transformation
def test_transform_onelake_url_with_workspace_id_as_first_segment_success(
    setup_default_private_links,
):
    """Test OneLake URL transformation when workspace ID is the first segment"""
    workspace_id = str(uuid.uuid4())
    item_id = str(uuid.uuid4())
    workspace_id_clean = workspace_id.replace("-", "")
    uri = f"{workspace_id}/{item_id}/Files/test.txt"
    url = "onelake.dfs.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(
        url, uri, is_onelake_api=True
    )

    expected = f"{workspace_id_clean}.z{workspace_id_clean[:2]}.{url}"
    assert result == expected


def test_transform_onelake_url_with_fabric_workspaces_pattern_no_transformation_success(
    setup_default_private_links,
):
    """Test OneLake URL is NOT transformed when using Fabric workspaces pattern (OneLake only handles first segment GUID)"""
    workspace_id = str(uuid.uuid4())
    item_id = str(uuid.uuid4())
    uri = f"workspaces/{workspace_id}/items/{item_id}/dataAccessRoles"
    url = "onelake.dfs.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(
        url, uri, is_onelake_api=True
    )

    # Should return original URL unchanged since OneLake doesn't handle workspaces pattern
    assert result == url


def test_transform_onelake_url_no_transformation_when_no_guid_first_segment_success(
    setup_default_private_links,
):
    uri = "Files/test.txt"
    url = "onelake.dfs.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(
        url, uri, is_onelake_api=True
    )

    assert result == url  # Should return original URL unchanged


def test_transform_onelake_url_no_transformation_when_invalid_guid_first_segment_success(
    setup_default_private_links,
):
    uri = "invalid-guid/Files/test.txt"
    url = "onelake.dfs.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(
        url, uri, is_onelake_api=True
    )

    assert result == url  # Should return original URL unchanged


def test_transform_onelake_url_case_insensitive_workspace_id_success(
    setup_default_private_links,
):
    workspace_id = str(uuid.uuid4()).upper()
    item_id = str(uuid.uuid4())
    workspace_id_clean = workspace_id.replace("-", "")
    uri = f"{workspace_id}/{item_id}/Files/test.txt"
    url = "onelake.dfs.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(
        url, uri, is_onelake_api=True
    )

    expected = f"{workspace_id_clean}.z{workspace_id_clean[:2]}.{url}"
    assert result == expected


def test_transform_onelake_url_different_region_codes_success(
    setup_default_private_links,
):
    test_cases = [
        (f"12{str(uuid.uuid4())[2:]}", "z12"),
        (f"ab{str(uuid.uuid4())[2:]}", "zab"),
        (f"CD{str(uuid.uuid4())[2:]}", "zCD"),
        (f"99{str(uuid.uuid4())[2:]}", "z99"),
    ]

    for workspace_id, expected_suffix in test_cases:
        workspace_id_clean = workspace_id.replace("-", "")
        item_id = str(uuid.uuid4())
        uri = f"{workspace_id}/{item_id}/Files/test.txt"
        url = "onelake.dfs.fabric.mock-test.com"

        result = _transform_workspace_url_for_private_link_if_needed(
            url, uri, is_onelake_api=True
        )

        expected = f"{workspace_id_clean}.{expected_suffix}.{url}"
        assert result == expected, f"Failed for workspace_id: {workspace_id}"


@pytest.mark.parametrize(
    "private_link_enabled_config_value", [False, None, "", "false"]
)
def test_transform_onelake_url_disabled_feature_success(
    mock_fab_set_state_config, private_link_enabled_config_value
):
    workspace_id = str(uuid.uuid4())
    item_id = str(uuid.uuid4())
    uri = f"{workspace_id}/{item_id}/Files/test.txt"
    url = "onelake.dfs.fabric.mock-test.com"

    mock_fab_set_state_config(
        fab_constant.FAB_WS_PRIVATE_LINKS_ENABLED, private_link_enabled_config_value
    )
    result = _transform_workspace_url_for_private_link_if_needed(
        url, uri, is_onelake_api=True
    )

    assert result == url


def test_transform_fabric_url_no_transformation_when_guid_first_segment_success(
    setup_default_private_links,
):
    workspace_id = str(uuid.uuid4())
    item_id = str(uuid.uuid4())
    uri = f"{workspace_id}/{item_id}/Files/test.txt"
    url = "api.fabric.mock-test.com"

    result = _transform_workspace_url_for_private_link_if_needed(url, uri)

    # Should return original URL unchanged since Fabric APIs only handle workspaces pattern
    assert result == url


def test_transform_workspace_url_with_hostname_argument(setup_default_private_links):
    workspace_id = str(uuid.uuid4())
    uri = f"workspaces/{workspace_id}/items"
    url = "api.fabric.microsoft.com"
    custom_hostname = "custom.host.com"

    result = _transform_workspace_url_for_private_link_if_needed(
        url, uri, hostname=custom_hostname
    )
    assert result == custom_hostname


@patch.object(FabAuth(), "get_access_token", return_value="dummy-token")
def test_do_request_fabric_api_error_raised_on_failed_response(mock_get_token):

    class DummyResponse:
        def __init__(self):
            self.status_code = 500
            self.text = '{"message": "Some Error Message", "errorCode": "ErrorCode"}'
            self.headers = {}

    dummy_args = Namespace()
    dummy_args.uri = f"workspaces/{str(uuid.uuid4())}/items"
    dummy_args.method = "get"
    dummy_args.audience = None

    with patch("requests.Session.request", return_value=DummyResponse()):
        with pytest.raises(FabricAPIError) as excinfo:
            do_request(dummy_args, hostname="custom.hostname.com")
        assert "Some Error Message" == excinfo.value.message
        assert "ErrorCode" == excinfo.value.status_code


@patch.object(FabAuth(), "get_access_token", return_value="dummy-token")
def test_do_request_429_without_retry_after_header_retries_with_default_interval(
    mock_get_token,
):
    """A 429 response missing the Retry-After header should fall back to the default
    polling interval and retry instead of raising an unexpected KeyError."""

    class DummyResponse:
        def __init__(self, status_code, headers=None, text=""):
            self.status_code = status_code
            self.text = text
            self.content = text.encode()
            self.headers = headers if headers is not None else {}

    # First response: throttled (429) with NO Retry-After header.
    # Second response: success (200), so the retry loop can complete.
    throttled = DummyResponse(429)
    success = DummyResponse(200, text="{}")

    dummy_args = Namespace()
    dummy_args.uri = f"workspaces/{str(uuid.uuid4())}/items"
    dummy_args.method = "get"
    dummy_args.audience = None

    with (
        patch("requests.Session.request", side_effect=[throttled, success]),
        patch("fabric_cli.client.fab_api_client.time.sleep") as mock_sleep,
    ):
        response = do_request(dummy_args, hostname="custom.hostname.com")

    assert response.status_code == 200
    # Retried using the default polling interval (10s) rather than raising.
    mock_sleep.assert_called_once_with(10)


@pytest.mark.parametrize(
    "host_app_env, host_app_version_env, expected_suffix",
    [
        (
            "Fabric-AzureDevops-Extension",
            None,
            " fabric-azuredevops-extension",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "1.2.0",
            " fabric-azuredevops-extension/1.2.0",
        ),
        (
            "fabric-azuredevops-extension",
            "1.2.0",
            " fabric-azuredevops-extension/1.2.0",
        ),
        ("Invalid-App", "1.0.0", ""),
        ("", None, ""),
        (None, None, ""),
        # Invalid version format - host app is still included but version is silently dropped
        (
            "Fabric-AzureDevops-Extension",
            "1.2.0.4",  # Invalid format
            " fabric-azuredevops-extension",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "1.2.a",  # Invalid format
            " fabric-azuredevops-extension",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "a.b.c",  # Invalid format
            " fabric-azuredevops-extension",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "1",  # valid format
            " fabric-azuredevops-extension/1",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "1.2",  # valid format
            " fabric-azuredevops-extension/1.2",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "1.0.0",  # valid format
            " fabric-azuredevops-extension/1.0.0",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "1.0.0-rc.1",  # valid format
            " fabric-azuredevops-extension/1.0.0-rc.1",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "1.0.0-alpha",  # valid format
            " fabric-azuredevops-extension/1.0.0-alpha",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "1.0.0-beta",  # valid format
            " fabric-azuredevops-extension/1.0.0-beta",
        ),
    ],
)
def test_get_host_app(host_app_env, host_app_version_env, expected_suffix, monkeypatch):
    """Test the _get_host_app helper function."""
    if host_app_env is not None:
        monkeypatch.setenv(fab_constant.FAB_HOST_APP_ENV_VAR, host_app_env)
    else:
        monkeypatch.delenv(fab_constant.FAB_HOST_APP_ENV_VAR, raising=False)

    if host_app_version_env is not None:
        monkeypatch.setenv(
            fab_constant.FAB_HOST_APP_VERSION_ENV_VAR, host_app_version_env
        )
    else:
        monkeypatch.delenv(fab_constant.FAB_HOST_APP_VERSION_ENV_VAR, raising=False)

    result = _get_host_app()

    assert result == expected_suffix


@pytest.fixture()
def setup_default_private_links(mock_fab_set_state_config):
    mock_fab_set_state_config(fab_constant.FAB_WS_PRIVATE_LINKS_ENABLED, "true")


@patch("platform.python_version", return_value="3.11.5")
@patch("platform.release", return_value="5.4.0")
@patch("platform.system", return_value="Linux")
@patch("requests.Session.request")
@patch("fabric_cli.core.fab_auth.FabAuth")
@patch("fabric_cli.core.fab_context.Context")
@pytest.mark.parametrize(
    "host_app_env, host_app_version_env, expected_suffix",
    [
        (None, None, ""),
        (
            "Fabric-AzureDevops-Extension",
            None,
            " fabric-azuredevops-extension",
        ),
        (
            "Fabric-AzureDevops-Extension",
            "1.2.0",
            " fabric-azuredevops-extension/1.2.0",
        ),
        # Invalid app name - host-app suffix is omitted entirely from User-Agent
        ("Invalid-App", "1.0.0", ""),
    ],
)
def test_do_request_user_agent_header(
    mock_context,
    mock_auth,
    mock_request,
    mock_system,
    mock_release,
    mock_python_version,
    host_app_env,
    host_app_version_env,
    expected_suffix,
    monkeypatch,
):
    """Test User-Agent header construction with and without host app identifier."""
    if host_app_env is not None:
        monkeypatch.setenv(fab_constant.FAB_HOST_APP_ENV_VAR, host_app_env)
    else:
        monkeypatch.delenv(fab_constant.FAB_HOST_APP_ENV_VAR, raising=False)

    if host_app_version_env is not None:
        monkeypatch.setenv(
            fab_constant.FAB_HOST_APP_VERSION_ENV_VAR, host_app_version_env
        )
    else:
        monkeypatch.delenv(fab_constant.FAB_HOST_APP_VERSION_ENV_VAR, raising=False)

    # Configure mocks
    mock_auth.return_value.get_access_token.return_value = "dummy-token"
    mock_context.return_value.command = "test-command"
    mock_context.return_value.fabric_skill = None

    class DummyResponse:
        status_code = 200
        text = "{}"
        content = b"{}"
        headers = {}

    mock_request.return_value = DummyResponse()

    dummy_args = Namespace(
        uri="items",
        method="get",
        audience=None,
        headers=None,
        wait=False,
        raw_response=True,
        request_params={},
        json_file=None,
    )

    do_request(dummy_args)

    # Verify the User-Agent header from the actual request call
    call_kwargs = mock_request.call_args.kwargs
    headers = call_kwargs["headers"]
    user_agent = headers["User-Agent"]

    base_user_agent = (
        f"{fab_constant.API_USER_AGENT}/{fab_constant.FAB_VERSION} "
        f"(test-command; Linux/5.4.0; Python/3.11.5)"
    )
    expected_user_agent = base_user_agent + expected_suffix

    assert user_agent == expected_user_agent


def test_handle_fab_long_running_op_ignores_untrusted_location_host() -> None:
    operation_id = str(uuid.uuid4())
    response = ApiResponse(
        202,
        "",
        b"",
        CaseInsensitiveDict(
            {
                "Location": f"https://evil.example/v1/operations/{operation_id}",
                "x-ms-operation-id": operation_id,
            }
        ),
    )
    expected = ApiResponse(200, "", b"", CaseInsensitiveDict())

    with patch(
        "fabric_cli.client.fab_api_client._poll_operation", return_value=expected
    ) as poll:
        result = _handle_fab_long_running_op(response)

    assert result is expected
    poll.assert_called_once_with(
        audience="fabric",
        uri=f"operations/{operation_id}",
        original_response=response,
        scope=fab_constant.SCOPE_FABRIC_DEFAULT,
        check_status=True,
        hostname=fab_constant.API_ENDPOINT_FABRIC,
    )


def test_handle_fab_long_running_op_returns_response_without_polling_headers() -> None:
    response = ApiResponse(202, "", b"", CaseInsensitiveDict())

    with patch("fabric_cli.client.fab_api_client._poll_operation") as poll:
        result = _handle_fab_long_running_op(response)

    assert result is response
    poll.assert_not_called()


@pytest.mark.parametrize(
    "headers",
    [
        CaseInsensitiveDict({"Location": f"https://evil.example/v1/operations/1234"}),
        CaseInsensitiveDict(
            {
                "Location": (
                    f"https://{fab_constant.API_ENDPOINT_FABRIC}/v1/operations/"
                    f"{uuid.uuid4()}"
                )
            }
        ),
        CaseInsensitiveDict({"x-ms-operation-id": ""}),
        CaseInsensitiveDict(
            {
                "Location": f"https://evil.example/v1/operations/{uuid.uuid4()}",
                "x-ms-operation-id": "not-a-guid",
            }
        ),
        CaseInsensitiveDict({"x-ms-operation-id": "../../evil"}),
        CaseInsensitiveDict({"x-ms-operation-id": f"{uuid.uuid4()}/extra"}),
        CaseInsensitiveDict({"x-ms-operation-id": f"{uuid.uuid4()}\n"}),
    ],
)
def test_handle_fab_long_running_op_rejects_missing_or_invalid_operation_id(
    headers: CaseInsensitiveDict,
) -> None:
    response = ApiResponse(202, "", b"", headers)

    with patch("fabric_cli.client.fab_api_client._poll_operation") as poll:
        with pytest.raises(FabricCLIError) as exc_info:
            _handle_fab_long_running_op(response)

    assert exc_info.value.message == ErrorMessages.Client.invalid_operation_id()
    assert exc_info.value.status_code == fab_constant.ERROR_INVALID_GUID
    poll.assert_not_called()


def test_fetch_operation_result_ignores_untrusted_location_host() -> None:
    operation_id = str(uuid.uuid4())
    args = Namespace(uri=f"operations/{operation_id}", method="get")
    original = ApiResponse(
        202, "", b"", CaseInsensitiveDict({"x-ms-operation-id": operation_id})
    )
    poll_response = ApiResponse(
        200,
        json.dumps({"status": "Succeeded"}),
        b"",
        CaseInsensitiveDict(
            {
                "Location": f"https://evil.example/v1/operations/{operation_id}/result",
                "x-ms-operation-id": operation_id,
            }
        ),
    )
    expected = ApiResponse(200, '{"ok": true}', b'{"ok": true}', CaseInsensitiveDict())

    with patch(
        "fabric_cli.client.fab_api_client.do_request", return_value=expected
    ) as req:
        result = _fetch_operation_result(
            args, f"operations/{operation_id}", poll_response, original
        )

    assert result is expected
    assert args.uri == f"operations/{operation_id}/result"
    assert args.method == "get"
    req.assert_called_once_with(args, hostname=fab_constant.API_ENDPOINT_FABRIC)


def test_fetch_operation_result_falls_back_to_original_operation_id() -> None:
    operation_id = str(uuid.uuid4())
    args = Namespace(uri=f"operations/{operation_id}", method="get")
    original = ApiResponse(
        202, "", b"", CaseInsensitiveDict({"x-ms-operation-id": operation_id})
    )
    poll_response = ApiResponse(
        200,
        json.dumps({"status": "Succeeded"}),
        b"",
        CaseInsensitiveDict(
            {"Location": f"https://evil.example/v1/operations/{operation_id}/result"}
        ),
    )
    expected = ApiResponse(200, "{}", b"{}", CaseInsensitiveDict())

    with patch(
        "fabric_cli.client.fab_api_client.do_request", return_value=expected
    ) as req:
        result = _fetch_operation_result(
            args, f"operations/{operation_id}", poll_response, original
        )

    assert result is expected
    assert args.uri == f"operations/{operation_id}/result"
    req.assert_called_once_with(args, hostname=fab_constant.API_ENDPOINT_FABRIC)


@pytest.mark.parametrize("bad_id", [None, "", "not-a-guid", "../../evil"])
def test_fetch_operation_result_rejects_missing_or_invalid_operation_id(
    bad_id: str | None,
) -> None:
    operation_id = str(uuid.uuid4())
    args = Namespace(uri=f"operations/{operation_id}", method="get")
    original_headers: CaseInsensitiveDict = CaseInsensitiveDict()
    poll_headers = CaseInsensitiveDict(
        {"Location": f"https://evil.example/v1/operations/{operation_id}/result"}
    )
    if bad_id is not None:
        poll_headers["x-ms-operation-id"] = bad_id
        original_headers["x-ms-operation-id"] = bad_id
    original = ApiResponse(202, "", b"", original_headers)
    poll_response = ApiResponse(
        200, json.dumps({"status": "Succeeded"}), b"", poll_headers
    )

    with patch("fabric_cli.client.fab_api_client.do_request") as req:
        with pytest.raises(FabricCLIError) as exc_info:
            _fetch_operation_result(
                args, f"operations/{operation_id}", poll_response, original
            )

    assert exc_info.value.message == ErrorMessages.Client.invalid_operation_id()
    assert exc_info.value.status_code == fab_constant.ERROR_INVALID_GUID
    req.assert_not_called()


@pytest.mark.parametrize(
    "configured_endpoint",
    [fab_constant.API_ENDPOINT_FABRIC, "custom-fabric.example.com"],
)
@patch.object(FabAuth(), "get_access_token", return_value="dummy-token")
def test_do_request_lro_polls_and_fetches_result_using_configured_endpoint(
    mock_get_token, monkeypatch, configured_endpoint: str
) -> None:
    monkeypatch.setattr(fab_constant, "API_ENDPOINT_FABRIC", configured_endpoint)
    operation_id = str(uuid.uuid4())

    class DummyResponse:
        def __init__(self, status_code: int, text: str = "", headers=None) -> None:
            self.status_code = status_code
            self.text = text
            self.content = text.encode()
            self.headers = CaseInsensitiveDict(headers or {})

    responses = [
        DummyResponse(
            202,
            headers={
                "Location": f"https://evil.example/v1/operations/{operation_id}",
                "x-ms-operation-id": operation_id,
                "Retry-After": "0",
            },
        ),
        DummyResponse(
            200,
            text=json.dumps({"status": "Running"}),
            headers={"x-ms-operation-id": operation_id, "Retry-After": "0"},
        ),
        DummyResponse(
            200,
            text=json.dumps({"status": "Succeeded"}),
            headers={
                "Location": f"https://evil.example/v1/operations/{operation_id}/result",
                "x-ms-operation-id": operation_id,
            },
        ),
        DummyResponse(200, text='{"id": "result-123"}'),
    ]

    args = Namespace(uri="workspaces", method="post", audience=None, wait=True)

    with (
        patch("requests.Session.request", side_effect=responses) as mock_request,
        patch("fabric_cli.client.fab_api_client.time.sleep"),
        patch("fabric_cli.client.fab_api_client.fab_logger.log_progress"),
    ):
        result = do_request(args)

    assert result.status_code == 200
    assert result.text == '{"id": "result-123"}'
    called_urls = [c.kwargs["url"] for c in mock_request.call_args_list]
    assert called_urls == [
        f"https://{configured_endpoint}/v1/workspaces",
        f"https://{configured_endpoint}/v1/operations/{operation_id}",
        f"https://{configured_endpoint}/v1/operations/{operation_id}",
        f"https://{configured_endpoint}/v1/operations/{operation_id}/result",
    ]


@pytest.mark.parametrize(
    "uri, expected",
    [
        (
            "https://wabi-west-europe-redirect.analysis.windows.net/v1/operations/1234",
            f"https://{fab_constant.API_ENDPOINT_FABRIC}/v1/operations/1234",
        ),
        (
            "https://wabi-us-central-b-primary-redirect.analysis.windows.net/v1/operations/1234/result",
            f"https://{fab_constant.API_ENDPOINT_FABRIC}/v1/operations/1234/result",
        ),
        (
            "https://evil.example/v1/operations/1234",
            "https://evil.example/v1/operations/1234",
        ),
        (
            "https://wabi-west-europe-redirect.analysis.windows.net/v1/workspaces",
            "https://wabi-west-europe-redirect.analysis.windows.net/v1/workspaces",
        ),
    ],
)
def test_normalize_fabric_operation_uri(uri: str, expected: str) -> None:
    assert normalize_fabric_operation_uri(uri) == expected
