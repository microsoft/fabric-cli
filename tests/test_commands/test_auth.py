# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import argparse
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import questionary

from fabric_cli.commands.auth import fab_auth
from fabric_cli.core import fab_constant, fab_state_config
from fabric_cli.core.fab_auth import FabAuth
from fabric_cli.core.fab_context import Context
from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.core.hiearchy.fab_hiearchy import Tenant
from fabric_cli.errors import ErrorMessages


class TestAuth:
    def test_init_with_interactive_auth(self, mock_fab_auth, mock_fab_context):
        # Arrange
        with patch(
            "fabric_cli.utils.fab_ui.prompt_select_item",
            return_value="Interactive with a web browser",
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            mock_fab_auth_instance = mock_fab_auth.get("instance")
            mock_fab_auth_instance.set_access_mode.assert_called_with("user", None)
            assert_get_access_token(mock_fab_auth_instance)
            assert result is True

            assert_fab_context(mock_fab_context)

    def test_init_with_interactive_auth_tenant_args(
        self,
        mock_fab_auth,
        mock_fab_context,
    ):
        # Arrange
        with patch(
            "fabric_cli.utils.fab_ui.prompt_select_item",
            return_value="Interactive with a web browser",
        ):
            args = prepare_auth_args({"tenant": "mock_tenant"})

            # Act
            result = fab_auth.init(args)

            # Assert
            mock_fab_auth_instance = mock_fab_auth.get("instance")
            mock_fab_auth_instance.set_access_mode.assert_called_with(
                "user", "mock_tenant"
            )
            assert_get_access_token(mock_fab_auth_instance)
            assert result is True

            assert_fab_context(mock_fab_context)

    def test_init_with_spn_empty_client_secret(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID:":
                return "mocked_client_id"
            elif ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with secret",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch("fabric_cli.utils.fab_ui.prompt_password", return_value=""),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_called_once()
            assert (
                mock_fab_ui_print_error.call_args[0][0].message
                == ErrorMessages.Auth.spn_auth_missing_client_secret()
            )
            assert (
                mock_fab_ui_print_error.call_args[0][0].status_code
                == fab_constant.ERROR_SPN_AUTH_MISSING
            )

            assert_fab_auth_not_called(mock_fab_auth)

    def test_init_with_spn_no_client_secret_ctrlc(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
        capsys,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID:":
                return "mocked_client_id"
            elif ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with secret",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password", side_effect=cancelled_prompt
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_not_called()  # No error message for CTRL+C
            assert_fab_auth_not_called(mock_fab_auth)
            assert_prompt_cancelled(capsys)

    def test_init_with_spn_client_secret_auth(
        self, mock_fab_auth, mock_fab_context, mock_fab_logger_log_warning
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID:":
                return "mocked_client_id"
            elif ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with secret",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password", return_value="mock_password"
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            mock_fab_logger_log_warning.assert_called_once()

            mock_fab_auth_instance = mock_fab_auth.get("instance")
            mock_fab_auth_instance.set_access_mode.assert_called_with(
                "service_principal", "mocked_tenant_id"
            )
            mock_fab_auth_instance.set_spn.assert_called_with(
                "mocked_client_id", password="mock_password"
            )
            assert_get_access_token(mock_fab_auth_instance)
            assert result is True

            mock_fab_context_instance = mock_fab_context.get("instance")
            assert mock_fab_context_instance.context == Tenant(
                name="Unknown", id="mocked_tenant_id"
            )

    def test_init_with_spn_federated_token_auth(
        self, mock_fab_auth, mock_fab_context, mock_fab_logger_log_warning
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID:":
                return "mocked_client_id"
            elif ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with federated credential",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password",
                return_value="mocked_federated_token",
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            mock_fab_logger_log_warning.assert_called_once()

            mock_fab_auth_instance = mock_fab_auth.get("instance")
            mock_fab_auth_instance.set_access_mode.assert_called_with(
                "service_principal", "mocked_tenant_id"
            )
            mock_fab_auth_instance.set_spn.assert_called_with(
                "mocked_client_id", client_assertion="mocked_federated_token"
            )
            assert_get_access_token(mock_fab_auth_instance)
            assert result is True

            assert_fab_context(mock_fab_context)

    def test_init_with_spn_empty_federated_token(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID:":
                return "mocked_client_id"
            elif ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with federated credential",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password",
                return_value="",
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_called_once()
            assert (
                mock_fab_ui_print_error.call_args[0][0].message
                == ErrorMessages.Auth.spn_auth_missing_federated_token()
            )
            assert (
                mock_fab_ui_print_error.call_args[0][0].status_code
                == fab_constant.ERROR_SPN_AUTH_MISSING
            )
            assert_fab_auth_not_called(mock_fab_auth)

    def test_init_with_spn_no_federated_token_ctrlc(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
        capsys,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID:":
                return "mocked_client_id"
            elif ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with federated credential",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password",
                side_effect=cancelled_prompt,
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_not_called()  # No error message for CTRL+C
            assert_fab_auth_not_called(mock_fab_auth)
            assert_prompt_cancelled(capsys)

    def test_init_with_spn_cert_auth(
        self, mock_fab_auth, mock_fab_context, mock_fab_logger_log_warning
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID:":
                return "mocked_client_id"
            elif ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            elif ask == "Enter certificate path (PEM, PKCS12 formats):":
                return "mocked_cert_path"
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with certificate",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password",
                return_value="mocked_cert_password",
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            mock_fab_logger_log_warning.assert_called_once()

            mock_fab_auth_instance = mock_fab_auth.get("instance")
            mock_fab_auth_instance.set_access_mode.assert_called_with(
                "service_principal", "mocked_tenant_id"
            )
            mock_fab_auth_instance.set_spn.assert_called_with(
                "mocked_client_id",
                cert_path="mocked_cert_path",
                password="mocked_cert_password",
            )
            mock_fab_auth_instance.get_access_token.assert_any_call(
                scope=fab_constant.SCOPE_FABRIC_DEFAULT
            )
            mock_fab_auth_instance.get_access_token.assert_any_call(
                scope=fab_constant.SCOPE_ONELAKE_DEFAULT
            )
            mock_fab_auth_instance.get_access_token.assert_any_call(
                scope=fab_constant.SCOPE_AZURE_DEFAULT
            )
            assert result is True

            mock_fab_context_instance = mock_fab_context.get("instance")
            assert mock_fab_context_instance.context == Tenant(
                name="Unknown", id="mocked_tenant_id"
            )

    def test_init_with_spn_cert_auth_no_tenant_id_ctrlc(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
        capsys,
    ):
        # Arrange
        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with certificate",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=cancelled_prompt),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_not_called()  # No error message for CTRL+C
            assert_fab_auth_not_called(mock_fab_auth)
            assert_prompt_cancelled(capsys)

    def test_init_with_spn_cert_auth_empty_tenant_id(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter tenant ID:":
                return ""  # Empty string
            return "mock_value"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with certificate",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password",
                return_value="mocked_cert_password",
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_called_once()
            assert (
                mock_fab_ui_print_error.call_args[0][0].message
                == ErrorMessages.Auth.spn_auth_missing_tenant_id()
            )
            assert (
                mock_fab_ui_print_error.call_args[0][0].status_code
                == fab_constant.ERROR_SPN_AUTH_MISSING
            )
            assert_fab_auth_not_called(mock_fab_auth)

    def test_init_with_spn_cert_auth_no_client_id_ctrlc(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
        capsys,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            if ask == "Enter client ID:":
                cancelled_prompt()
            else:
                return "mock_value"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with certificate",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password",
                return_value="mocked_cert_password",
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_not_called()  # No error message for CTRL+C
            assert_fab_auth_not_called(mock_fab_auth)
            assert_prompt_cancelled(capsys)

    def test_init_with_spn_cert_auth_empty_client_id(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            if ask == "Enter client ID:":
                return ""  # Empty string
            return "mock_value"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with certificate",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password",
                return_value="mocked_cert_password",
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_called_once()
            assert (
                mock_fab_ui_print_error.call_args[0][0].message
                == ErrorMessages.Auth.spn_auth_missing_client_id()
            )
            assert (
                mock_fab_ui_print_error.call_args[0][0].status_code
                == fab_constant.ERROR_SPN_AUTH_MISSING
            )
            assert_fab_auth_not_called(mock_fab_auth)

    def test_init_with_spn_cert_auth_no_certificate_ctrlc(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
        capsys,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID:":
                return "mocked_client_id"
            elif ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            elif ask == "Enter certificate path (PEM, PKCS12 formats):":
                cancelled_prompt()
            else:
                return "mock_value"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with certificate",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password",
                return_value="mocked_cert_password",
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_not_called()  # No error message for CTRL+C
            assert_fab_auth_not_called(mock_fab_auth)
            assert_prompt_cancelled(capsys)

    def test_init_with_spn_cert_auth_empty_certificate(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID:":
                return "mocked_client_id"
            elif ask == "Enter tenant ID:":
                return "mocked_tenant_id"
            elif ask == "Enter certificate path (PEM, PKCS12 formats):":
                return ""  # Empty string
            return "mock_value"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Service principal authentication with certificate",
            ),
            patch("fabric_cli.utils.fab_ui.prompt_ask", side_effect=mock_prompt_ask),
            patch(
                "fabric_cli.utils.fab_ui.prompt_password",
                return_value="mocked_cert_password",
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_called_once()
            assert (
                mock_fab_ui_print_error.call_args[0][0].message
                == ErrorMessages.Auth.spn_auth_missing_cert_path()
            )
            assert (
                mock_fab_ui_print_error.call_args[0][0].status_code
                == fab_constant.ERROR_SPN_AUTH_MISSING
            )
            assert_fab_auth_not_called(mock_fab_auth)

    def test_init_with_mi_auth_system_assigned(
        self,
        mock_fab_auth,
        mock_fab_context,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID (only for User Assigned):":
                return ""
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Managed identity authentication",
            ),
            patch(
                "fabric_cli.utils.fab_ui.prompt_ask",
                side_effect=mock_prompt_ask,
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            mock_fab_auth_instance = mock_fab_auth.get("instance")
            mock_fab_auth_instance.set_access_mode.assert_called_with(
                "managed_identity"
            )
            mock_fab_auth_instance.set_managed_identity.assert_called_with("")
            mock_fab_auth_instance.get_access_token.assert_any_call(
                scope=fab_constant.SCOPE_FABRIC_DEFAULT
            )
            mock_fab_auth_instance.get_access_token.assert_any_call(
                scope=fab_constant.SCOPE_ONELAKE_DEFAULT
            )
            mock_fab_auth_instance.get_access_token.assert_any_call(
                scope=fab_constant.SCOPE_AZURE_DEFAULT
            )
            assert result is True

            mock_fab_context_instance = mock_fab_context.get("instance")
            assert mock_fab_context_instance.context == Tenant(
                name="Unknown", id="mocked_tenant_id"
            )

    def test_init_with_mi_auth_user_assigned(self, mock_fab_auth, mock_fab_context):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID (only for User Assigned):":
                return "mocked_client_id"
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Managed identity authentication",
            ),
            patch(
                "fabric_cli.utils.fab_ui.prompt_ask",
                side_effect=mock_prompt_ask,
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            mock_fab_auth_instance = mock_fab_auth.get("instance")
            mock_fab_auth_instance.set_access_mode.assert_called_with(
                "managed_identity"
            )
            mock_fab_auth_instance.set_managed_identity.assert_called_with(
                "mocked_client_id"
            )
            assert_get_access_token(mock_fab_auth_instance)
            assert result is True

            assert_fab_context(mock_fab_context)

    def test_init_with_mi_auth_system_assigned_command_line(
        self, mock_fab_auth, mock_fab_context
    ):
        args = prepare_auth_args({"identity": True})

        # Act
        fab_auth.init(args)

        # Assert
        mock_fab_auth_instance = mock_fab_auth.get("instance")
        mock_fab_auth_instance.set_access_mode.assert_called_with("managed_identity")
        mock_fab_auth_instance.set_managed_identity.assert_called_with(None)
        assert_get_access_token(mock_fab_auth_instance)

        mock_fab_context_instance = mock_fab_context.get("instance")
        assert mock_fab_context_instance.context == Tenant(
            name="Unknown", id="mocked_tenant_id"
        )

    def test_init_with_mi_auth_user_assigned_command_line(
        self, mock_fab_auth, mock_fab_context
    ):
        args = prepare_auth_args({"identity": True, "username": "mocked_client_id"})

        fab_auth.init(args)

        mock_fab_auth_instance = mock_fab_auth.get("instance")
        mock_fab_auth_instance.set_access_mode.assert_called_with("managed_identity")
        mock_fab_auth_instance.set_managed_identity.assert_called_with(
            "mocked_client_id"
        )
        assert_get_access_token(mock_fab_auth_instance)

    def test_init_with_mi_auth_ctrlc(
        self,
        mock_fab_auth,
        mock_fab_logger_log_warning,
        mock_fab_ui_print_error,
        capsys,
    ):
        # Arrange
        def mock_prompt_ask(ask):
            if ask == "Enter client ID (only for User Assigned):":
                return cancelled_prompt()
            else:
                return "unknown ask"

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Managed identity authentication",
            ),
            patch(
                "fabric_cli.utils.fab_ui.prompt_ask",
                side_effect=mock_prompt_ask,
            ),
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is None
            mock_fab_logger_log_warning.assert_called_once()
            mock_fab_ui_print_error.assert_not_called()  # No error message for CTRL+C
            assert_fab_auth_not_called(mock_fab_auth)
            assert_prompt_cancelled(capsys)

    def test_init_with_tenant_args_auth(
        self, mock_fab_auth, mock_fab_context, mock_fab_logger_log_warning
    ):
        # Arrange
        args = prepare_auth_args(
            {
                "username": "mock_user_name",
                "password": "mock_password",
                "tenant": "mock_tenant",
            }
        )

        # Act
        fab_auth.init(args)

        # Assert
        mock_fab_auth_instance = mock_fab_auth.get("instance")
        mock_fab_auth_instance.set_access_mode.assert_called_with(
            "service_principal", "mock_tenant"
        )
        mock_fab_auth_instance.set_spn.assert_called_with(
            "mock_user_name", password="mock_password"
        )
        assert_get_access_token(mock_fab_auth_instance)

        mock_fab_context_instance = mock_fab_context.get("instance")
        assert mock_fab_context_instance.context == Tenant(
            name="Unknown", id="mocked_tenant_id"
        )

    def test_init_with_tenant_and_cert_args_auth(
        self, mock_fab_auth, mock_fab_context, mock_fab_logger_log_warning
    ):
        # Arrange
        args = prepare_auth_args(
            {
                "username": "mock_user_name",
                "certificate": "mock_cert",
                "tenant": "mock_tenant",
            }
        )

        # Act
        fab_auth.init(args)

        # Assert
        mock_fab_auth_instance = mock_fab_auth.get("instance")
        mock_fab_auth_instance.set_access_mode.assert_called_with(
            "service_principal", "mock_tenant"
        )
        mock_fab_auth_instance.set_spn.assert_called_with(
            "mock_user_name", cert_path="mock_cert", password=None
        )
        assert_get_access_token(mock_fab_auth_instance)

        mock_fab_context_instance = mock_fab_context.get("instance")
        assert mock_fab_context_instance.context == Tenant(
            name="Unknown", id="mocked_tenant_id"
        )

    def test_init_with_args_auth_missing_arg_raise_exception(self):
        # Test without tenant
        # Arrange
        args_without_tenant = argparse.Namespace(
            username="mock_user_name",
            password="mock_password",
            tenant=None,
            identity=None,
            certificate=None,
            federated_token=None,
        )

        # Act
        with pytest.raises(FabricCLIError) as ex:
            fab_auth.init(args_without_tenant)
        assert ex.value.status_code == fab_constant.ERROR_INVALID_INPUT

        # Test without password
        # Arrange
        args_without_password_nor_cert = argparse.Namespace(
            username="mock_user_name",
            password=None,
            tenant="mock_tenant",
            identity=None,
            certificate=None,
            federated_token=None,
        )

        # Act
        with pytest.raises(FabricCLIError) as ex:
            fab_auth.init(args_without_password_nor_cert)
        assert ex.value.status_code == fab_constant.ERROR_INVALID_INPUT

        # Test without username
        # Arrange
        args_without_user = argparse.Namespace(
            username=None,
            password="mock_password",
            tenant="mock_tenant",
            identity=None,
            certificate=None,
            federated_token=None,
        )

        # Act
        with pytest.raises(FabricCLIError) as ex:
            fab_auth.init(args_without_user)
        assert ex.value.status_code == fab_constant.ERROR_INVALID_INPUT

    def test_auth_logout(
        self, mock_fab_context, mock_print_done, mock_fab_state_config
    ):
        # Arrange
        args = argparse.Namespace()

        # Act
        with patch.object(
            fab_auth.utils_mem_store, "clear_caches"
        ) as mock_clear_caches:
            fab_auth.logout(args)

        # Assert
        mock_clear_caches.assert_called_once_with()
        mock_fab_context_instance = mock_fab_context.get("instance")
        mock_fab_context_instance.reset_context.assert_called_once()

        mock_fab_state_config_instance = mock_fab_state_config.get("instance")
        mock_fab_state_config_instance.set_config.assert_any_call(
            fab_constant.FAB_DEFAULT_CAPACITY, ""
        )
        mock_fab_state_config_instance.set_config.assert_any_call(
            fab_constant.FAB_DEFAULT_CAPACITY_ID, ""
        )
        mock_fab_state_config_instance.set_config.assert_any_call(
            fab_constant.FAB_LOCAL_DEFINITION_LABELS, ""
        )
        mock_fab_state_config_instance.set_config.assert_any_call(
            fab_constant.FAB_DEFAULT_AZ_SUBSCRIPTION_ID, ""
        )
        mock_fab_state_config_instance.set_config.assert_any_call(
            fab_constant.FAB_DEFAULT_AZ_ADMIN, ""
        )
        mock_fab_state_config_instance.set_config.assert_any_call(
            fab_constant.FAB_DEFAULT_AZ_RESOURCE_GROUP, ""
        )
        mock_fab_state_config_instance.set_config.assert_any_call(
            fab_constant.FAB_DEFAULT_AZ_LOCATION, ""
        )

        mock_print_done.assert_called_once()

    def test_auth_status(self, mock_fab_auth, capsys):
        # Arrange
        args = argparse.Namespace(
            command="auth",
            auth_subcommand="status",
            output_format="text",
        )
        auth = mock_fab_auth["instance"]
        with (
            patch.object(auth, "get_identity_type", return_value="user"),
            patch(
                "fabric_cli.commands.auth.fab_auth._get_token_info_from_bearer_token",
                return_value={
                    "appid": "mocked_appid",
                    "upn": "mocked_upn",
                    "oid": "mocked_oid",
                    "tid": "mocked_tenant_id",
                },
            ),
        ):
            # Act
            fab_auth.status(args)

        # Assert
        captured = capsys.readouterr()
        assert "Logged In: True" in captured.out
        assert "Account: mocked_upn" in captured.out
        assert "Principal ID: mocked_oid" in captured.out
        assert "Tenant ID: mocked_tenant_id" in captured.out
        assert "App ID: mocked_appid" in captured.out
        assert (
            "Token Fabric PowerBI: mock************************************"
            in captured.out
        )
        assert "Token Storage: mock************************************" in captured.out
        assert "Token Azure: mock************************************" in captured.out

    def test_auth_status_azure_cli_session_available(self, mock_fab_auth, capsys):
        args = argparse.Namespace(
            command="auth",
            auth_subcommand="status",
            output_format="text",
        )
        auth = mock_fab_auth["instance"]

        with (
            patch.object(auth, "get_identity_type", return_value="azure_cli"),
            patch(
                "fabric_cli.commands.auth.fab_auth._get_token_info_from_bearer_token",
                return_value={"tid": "mocked_tenant_id"},
            ),
        ):
            fab_auth.status(args)

        captured = capsys.readouterr()
        assert "Logged in to app.fabric.microsoft.com" in captured.err
        assert "Authentication Mode: Azure CLI" in captured.out
        assert "Azure CLI Session: Available" in captured.out
        assert "Logged In: True" in captured.out

    def test_auth_status_azure_cli_session_unavailable(self, mock_fab_auth, capsys):
        args = argparse.Namespace(
            command="auth",
            auth_subcommand="status",
            output_format="text",
        )
        auth = mock_fab_auth["instance"]
        auth.get_access_token.side_effect = FabricCLIError(
            ErrorMessages.Auth.azure_cli_not_available(),
            fab_constant.ERROR_AUTHENTICATION_FAILED,
        )

        with patch.object(auth, "get_identity_type", return_value="azure_cli"):
            fab_auth.status(args)

        captured = capsys.readouterr()
        assert "Not logged in to app.fabric.microsoft.com" in captured.err
        assert "Authentication Mode: Azure CLI" in captured.out
        assert "Azure CLI Session: Unavailable" in captured.out
        assert "Logged In: False" in captured.out

    def test_auth_status_identity_drift_during_token_masking(
        self, mock_fab_auth, capsys
    ):
        """Status should report logged-out state after Azure CLI identity drift."""
        args = argparse.Namespace(
            command="auth",
            auth_subcommand="status",
            output_format="text",
        )
        auth = mock_fab_auth["instance"]
        auth._auth_info = {
            fab_constant.IDENTITY_TYPE: "azure_cli",
            fab_constant.FAB_TENANT_ID: "previous-tenant",
        }
        auth.get_tenant_id.side_effect = lambda: auth._auth_info.get(
            fab_constant.FAB_TENANT_ID
        )

        def get_access_token(*args, **kwargs):
            if auth.get_access_token.call_count <= 2:
                return "mocked_access_token"
            auth._auth_info = {}
            raise FabricCLIError(
                ErrorMessages.Auth.azure_cli_identity_changed(),
                fab_constant.ERROR_AUTHENTICATION_FAILED,
            )

        auth.get_access_token.side_effect = get_access_token

        with patch(
            "fabric_cli.commands.auth.fab_auth._get_token_info_from_bearer_token",
            return_value={"tid": "previous-tenant"},
        ):
            fab_auth.status(args)

        captured = capsys.readouterr()
        assert "Not logged in to app.fabric.microsoft.com" in captured.err
        assert "Authentication Mode: Azure CLI" not in captured.out
        assert "Azure CLI Session:" not in captured.out
        assert "Account: N/A" in captured.out
        assert "Principal ID: N/A" in captured.out
        assert "Tenant ID: N/A" in captured.out
        assert "App ID: N/A" in captured.out
        assert "Token Fabric PowerBI: N/A" in captured.out
        assert "Token Storage: N/A" in captured.out
        assert "Token Azure: N/A" in captured.out
        assert "Logged In: False" in captured.out
        assert "previous-tenant" not in captured.out

    def test_auth_status_identity_drift_preserves_environment_tokens(
        self, mock_fab_auth, capsys
    ):
        args = argparse.Namespace(
            command="auth",
            auth_subcommand="status",
            output_format="text",
        )
        auth = mock_fab_auth["instance"]
        auth._auth_info = {
            fab_constant.IDENTITY_TYPE: "azure_cli",
            fab_constant.FAB_TENANT_ID: "previous-tenant",
        }
        auth.get_tenant_id.side_effect = lambda: auth._auth_info.get(
            fab_constant.FAB_TENANT_ID
        )

        def get_access_token(scope, **kwargs):
            if auth.get_access_token.call_count <= 2:
                return "azure_cli_token"
            if auth.get_access_token.call_count == 3:
                auth._auth_info = {}
                raise FabricCLIError(
                    ErrorMessages.Auth.azure_cli_identity_changed(),
                    fab_constant.ERROR_AUTHENTICATION_FAILED,
                )
            if scope == fab_constant.SCOPE_FABRIC_DEFAULT:
                return "fabe_environment_token"
            if scope == fab_constant.SCOPE_ONELAKE_DEFAULT:
                return "onel_environment_token"
            return "azur_environment_token"

        auth.get_access_token.side_effect = get_access_token

        with patch(
            "fabric_cli.commands.auth.fab_auth._get_token_info_from_bearer_token",
            side_effect=lambda token: (
                {"upn": "environment-user", "tid": "environment-tenant"}
                if token == b"fabe_environment_token"
                else {"tid": "previous-tenant"}
            ),
        ):
            fab_auth.status(args)

        captured = capsys.readouterr()
        assert "Logged in to app.fabric.microsoft.com" in captured.err
        assert "Authentication Mode: Azure CLI" not in captured.out
        assert "Azure CLI Session:" not in captured.out
        assert "Account: environment-user" in captured.out
        assert "Tenant ID: environment-tenant" in captured.out
        assert (
            "Token Fabric PowerBI: fabe************************************"
            in captured.out
        )
        assert "Token Storage: onel************************************" in captured.out
        assert "Token Azure: azur************************************" in captured.out
        assert "Logged In: True" in captured.out
        assert "previous-tenant" not in captured.out

    @pytest.mark.parametrize("initial_identity_type", ["user", None])
    def test_auth_status_refreshes_metadata_after_env_var_token_drift_success(
        self, mock_fab_auth, capsys, initial_identity_type
    ):
        args = argparse.Namespace(
            command="auth",
            auth_subcommand="status",
            output_format="text",
        )
        auth = mock_fab_auth["instance"]
        auth._auth_info = {
            fab_constant.FAB_TENANT_ID: "previous-tenant",
            fab_constant.FAB_PRINCIPAL_ID: "previous-principal",
        }
        if initial_identity_type is not None:
            auth._auth_info[fab_constant.IDENTITY_TYPE] = initial_identity_type
        auth.get_tenant_id.side_effect = lambda: auth._auth_info.get(
            fab_constant.FAB_TENANT_ID
        )

        def get_access_token(scope, **kwargs):
            if auth.get_access_token.call_count == 1:
                auth._auth_info = {}
                raise FabricCLIError(
                    ErrorMessages.Auth.env_var_token_session_identity_drift(),
                    fab_constant.ERROR_AUTHENTICATION_FAILED,
                )
            auth._auth_info.update(
                {
                    fab_constant.FAB_TENANT_ID: "environment-tenant",
                    fab_constant.FAB_PRINCIPAL_ID: "environment-principal",
                }
            )
            if scope == fab_constant.SCOPE_FABRIC_DEFAULT:
                return "fabe_environment_token"
            if scope == fab_constant.SCOPE_ONELAKE_DEFAULT:
                return "onel_environment_token"
            return "azur_environment_token"

        auth.get_access_token.side_effect = get_access_token

        with (
            patch.object(
                auth,
                "get_identity_type",
                side_effect=lambda: auth._auth_info.get(fab_constant.IDENTITY_TYPE),
            ),
            patch(
                "fabric_cli.commands.auth.fab_auth._get_token_info_from_bearer_token",
                return_value={
                    "upn": "environment-user",
                    "oid": "environment-principal",
                    "tid": "environment-tenant",
                    "appid": "environment-app",
                },
            ),
        ):
            fab_auth.status(args)

        captured = capsys.readouterr()
        assert "Logged in to app.fabric.microsoft.com" in captured.err
        assert "Account: environment-user" in captured.out
        assert "Principal ID: environment-principal" in captured.out
        assert "Tenant ID: environment-tenant" in captured.out
        assert "App ID: environment-app" in captured.out
        assert (
            "Token Fabric PowerBI: fabe************************************"
            in captured.out
        )
        assert "Token Storage: onel************************************" in captured.out
        assert "Token Azure: azur************************************" in captured.out
        assert "Logged In: True" in captured.out
        assert "previous-tenant" not in captured.out
        assert "previous-principal" not in captured.out

    def test_auth_status_without_identity_preserves_available_tokens(
        self, mock_fab_auth, capsys
    ):
        args = argparse.Namespace(
            command="auth",
            auth_subcommand="status",
            output_format="text",
        )
        auth = mock_fab_auth["instance"]

        with (
            patch.object(auth, "get_identity_type", return_value=None),
            patch(
                "fabric_cli.commands.auth.fab_auth._get_token_info_from_bearer_token",
                return_value={},
            ),
        ):
            fab_auth.status(args)

        captured = capsys.readouterr()
        assert "Logged in to app.fabric.microsoft.com" in captured.err
        assert "Logged In: True" in captured.out
        assert (
            "Token Fabric PowerBI: mock************************************"
            in captured.out
        )
        assert "Token Storage: mock************************************" in captured.out
        assert "Token Azure: mock************************************" in captured.out
        assert [
            token_call.args[0] for token_call in auth.get_access_token.call_args_list
        ] == [
            fab_constant.SCOPE_FABRIC_DEFAULT,
            fab_constant.SCOPE_FABRIC_DEFAULT,
            fab_constant.SCOPE_ONELAKE_DEFAULT,
            fab_constant.SCOPE_AZURE_DEFAULT,
        ]
        assert all(
            token_call.kwargs == {"interactive_renew": False}
            for token_call in auth.get_access_token.call_args_list
        )

    def test_init_when_user_cancels_the_prompt(
        self, mock_fab_auth, mock_fab_context, mock_fab_logger_log_warning, capsys
    ):

        # Arrange
        with patch(
            "fabric_cli.utils.fab_ui.prompt_select_item",
            side_effect=cancelled_prompt,
        ):
            args = prepare_auth_args()

            # Act
            result = fab_auth.init(args)

            # Assert
            assert result is False
            mock_fab_logger_log_warning.assert_not_called()
            assert_fab_auth_not_called(mock_fab_auth)
            assert_prompt_cancelled(capsys)


class TestAuthAzureCli:
    """Command-level tests for Azure CLI auth paths."""

    def test_init_with_azure_cli_flag_success(self, mock_fab_auth, mock_fab_context):
        """fab auth login --azure-cli should set azure_cli mode."""
        args = prepare_auth_args({"azure_cli": True})

        result = fab_auth.init(args)

        mock_fab_auth_instance = mock_fab_auth.get("instance")
        mock_fab_auth_instance.set_access_mode.assert_called_with("azure_cli")
        assert_get_access_token(mock_fab_auth_instance)
        assert result is True

    @pytest.mark.parametrize(
        ("other_auth_arg", "expected_flag"),
        [
            pytest.param({"tenant": "my-tenant"}, "--tenant", id="tenant"),
            pytest.param({"identity": True}, "--identity", id="identity"),
            pytest.param({"username": "client-id"}, "--username", id="username"),
            pytest.param({"password": "client-secret"}, "--password", id="password"),
            pytest.param(
                {"certificate": "certificate.pem"},
                "--certificate",
                id="certificate",
            ),
            pytest.param(
                {"federated_token": "federated-token"},
                "--federated-token",
                id="federated-token",
            ),
        ],
    )
    def test_init_with_azure_cli_flag_rejects_other_auth_args_failure(
        self, mock_fab_auth, other_auth_arg, expected_flag
    ):
        """Azure CLI auth cannot be combined with another auth mode."""
        args = prepare_auth_args({"azure_cli": True, **other_auth_arg})

        with pytest.raises(FabricCLIError) as ex:
            fab_auth.init(args)

        assert ex.value.status_code == fab_constant.ERROR_INVALID_INPUT
        assert ex.value.message == (
            ErrorMessages.Auth.incompatible_authentication_arguments(
                ["--azure-cli", expected_flag]
            )
        )
        assert_fab_auth_not_called(mock_fab_auth)

    def test_init_with_interactive_azure_cli_selection_success(
        self, mock_fab_auth, mock_fab_context
    ):
        """Interactive menu Azure CLI selection should set azure_cli mode."""
        with patch(
            "fabric_cli.utils.fab_ui.prompt_select_item",
            return_value="Azure CLI (existing 'az login' session)",
        ):
            args = prepare_auth_args()
            result = fab_auth.init(args)

        mock_fab_auth_instance = mock_fab_auth.get("instance")
        mock_fab_auth_instance.set_access_mode.assert_called_with("azure_cli")
        assert_get_access_token(mock_fab_auth_instance)
        assert_fab_context(mock_fab_context)
        assert result is True

    def test_interactive_azure_cli_selection_rejects_tenant_failure(
        self, mock_fab_auth
    ):
        args = prepare_auth_args({"tenant": "my-tenant"})

        with (
            patch(
                "fabric_cli.utils.fab_ui.prompt_select_item",
                return_value="Azure CLI (existing 'az login' session)",
            ),
            pytest.raises(FabricCLIError) as ex,
        ):
            fab_auth.init(args)

        assert ex.value.status_code == fab_constant.ERROR_INVALID_INPUT
        assert ex.value.message == (
            ErrorMessages.Auth.incompatible_authentication_arguments(
                ["--azure-cli", "--tenant"]
            )
        )
        assert_fab_auth_not_called(mock_fab_auth)

    def test_azure_cli_token_acquisition_error_propagates_failure(
        self, mock_fab_auth, mock_fab_context
    ):
        """If token acquisition fails, error propagates (no rollback, consistent with MSAL)."""
        args = prepare_auth_args({"azure_cli": True})
        mock_fab_auth_instance = mock_fab_auth.get("instance")
        mock_fab_auth_instance.get_access_token.side_effect = FabricCLIError(
            ErrorMessages.Auth.azure_cli_not_available(),
            fab_constant.ERROR_AUTHENTICATION_FAILED,
        )

        with pytest.raises(FabricCLIError) as ex:
            fab_auth.init(args)

        assert ex.value.message == ErrorMessages.Auth.azure_cli_not_available()
        assert ex.value.status_code == fab_constant.ERROR_AUTHENTICATION_FAILED
        mock_fab_auth_instance.set_access_mode.assert_called_with("azure_cli")


class TestAuthRedirectPort:
    """Command-level tests for fixed browser callback ports."""

    def test_redirect_port_starts_browser_authentication_success(
        self, mock_fab_auth: dict[str, Any], mock_fab_context: dict[str, Any]
    ) -> None:
        args = prepare_auth_args({"redirect_port": 8400, "tenant": "tenant-id"})

        with patch("fabric_cli.utils.fab_ui.prompt_select_item") as prompt:
            result = fab_auth.init(args)

        prompt.assert_not_called()
        auth = mock_fab_auth["instance"]
        auth.set_access_mode.assert_called_once_with(
            "user", "tenant-id", enable_broker=False
        )
        auth._set_broker_enabled.assert_called_once_with(True)
        for scope in [
            fab_constant.SCOPE_FABRIC_DEFAULT,
            fab_constant.SCOPE_ONELAKE_DEFAULT,
            fab_constant.SCOPE_AZURE_DEFAULT,
        ]:
            auth.get_access_token.assert_any_call(scope=scope, redirect_port=8400)
        assert_fab_context(mock_fab_context)
        assert result is True

    @pytest.mark.parametrize("redirect_port", [-1, 0, 65536])
    def test_redirect_port_rejects_out_of_range_value_failure(
        self, mock_fab_auth: dict[str, Any], redirect_port: int
    ) -> None:
        args = prepare_auth_args({"redirect_port": redirect_port})

        with pytest.raises(FabricCLIError) as ex:
            fab_auth.init(args)

        assert ex.value.status_code == fab_constant.ERROR_INVALID_INPUT
        assert ex.value.message == ErrorMessages.Auth.invalid_redirect_port()
        assert_fab_auth_not_called(mock_fab_auth)

    @pytest.mark.parametrize(
        ("other_auth_arg", "expected_flag"),
        [
            pytest.param({"azure_cli": True}, "--azure-cli", id="azure-cli"),
            pytest.param({"identity": True}, "--identity", id="identity"),
            pytest.param({"username": "client-id"}, "--username", id="username"),
            pytest.param({"username": ""}, "--username", id="empty-username"),
            pytest.param({"password": "secret"}, "--password", id="password"),
            pytest.param({"password": ""}, "--password", id="empty-password"),
            pytest.param(
                {"certificate": "certificate.pem"},
                "--certificate",
                id="certificate",
            ),
            pytest.param(
                {"certificate": ""},
                "--certificate",
                id="empty-certificate",
            ),
            pytest.param(
                {"federated_token": "token"},
                "--federated-token",
                id="federated-token",
            ),
            pytest.param(
                {"federated_token": ""},
                "--federated-token",
                id="empty-federated-token",
            ),
        ],
    )
    def test_redirect_port_rejects_non_user_authentication_failure(
        self,
        mock_fab_auth: dict[str, Any],
        other_auth_arg: dict[str, Any],
        expected_flag: str,
    ) -> None:
        args = prepare_auth_args({"redirect_port": 8400, **other_auth_arg})

        with pytest.raises(FabricCLIError) as ex:
            fab_auth.init(args)

        assert ex.value.status_code == fab_constant.ERROR_INVALID_INPUT
        assert ex.value.message == (
            ErrorMessages.Auth.incompatible_authentication_arguments(
                ["--redirect-port", expected_flag]
            )
        )
        assert_fab_auth_not_called(mock_fab_auth)

    @pytest.mark.parametrize("redirect_port", [1, 65535])
    def test_redirect_port_accepts_boundary_value_success(
        self,
        mock_fab_auth: dict[str, Any],
        mock_fab_context: dict[str, Any],
        redirect_port: int,
    ) -> None:
        args = prepare_auth_args({"redirect_port": redirect_port})

        result = fab_auth.init(args)

        auth = mock_fab_auth["instance"]
        auth.set_access_mode.assert_called_once_with("user", None, enable_broker=False)
        auth._set_broker_enabled.assert_called_once_with(True)
        auth.get_access_token.assert_any_call(
            scope=fab_constant.SCOPE_FABRIC_DEFAULT,
            redirect_port=redirect_port,
        )
        assert result is True

    def test_redirect_port_restores_broker_after_failure(
        self, mock_fab_auth: dict[str, Any]
    ) -> None:
        args = prepare_auth_args({"redirect_port": 8400, "tenant": "tenant-id"})
        auth = mock_fab_auth["instance"]
        original_error = FabricCLIError(
            ErrorMessages.Auth.redirect_port_unavailable(8400),
            fab_constant.ERROR_AUTHENTICATION_FAILED,
        )
        auth.get_access_token.side_effect = original_error

        with pytest.raises(FabricCLIError) as ex:
            fab_auth.init(args)

        assert ex.value is original_error
        auth.set_access_mode.assert_called_once_with(
            "user", "tenant-id", enable_broker=False
        )
        auth._set_broker_enabled.assert_called_once_with(True)


class TestAuthArgumentValidation:
    def test_service_principal_certificate_allows_password(
        self, mock_fab_auth, mock_fab_context
    ):
        args = prepare_auth_args(
            {
                "username": "client-id",
                "tenant": "tenant-id",
                "certificate": "certificate.pem",
                "password": "certificate-password",
            }
        )

        fab_auth.init(args)

        mock_fab_auth_instance = mock_fab_auth.get("instance")
        mock_fab_auth_instance.set_access_mode.assert_called_with(
            "service_principal", "tenant-id"
        )
        mock_fab_auth_instance.set_spn.assert_called_with(
            "client-id",
            cert_path="certificate.pem",
            password="certificate-password",
        )
        assert_get_access_token(mock_fab_auth_instance)
        assert_fab_context(mock_fab_context)


# Helpers


def assert_fab_context(mock_fab_context):
    mock_fab_context_instance = mock_fab_context.get("instance")
    assert mock_fab_context_instance.context == Tenant(
        name="Unknown", id="mocked_tenant_id"
    )


def prepare_auth_args(args=None):
    args = args or {}  # Ensure args is a dictionary
    return MagicMock(
        **{
            key: args.get(key)
            for key in [
                "username",
                "password",
                "tenant",
                "identity",
                "certificate",
                "federated_token",
                "azure_cli",
                "redirect_port",
            ]
        }
    )


def assert_fab_auth_not_called(mock_fab_auth):
    mock_fab_auth_instance = mock_fab_auth.get("instance")
    mock_fab_auth_instance.set_access_mode.assert_not_called()
    mock_fab_auth_instance.set_tenant.assert_not_called()
    mock_fab_auth_instance.set_spn.assert_not_called()
    mock_fab_auth_instance.get_access_token.assert_not_called()


def assert_get_access_token(mock_fab_auth_instance):
    mock_fab_auth_instance.get_access_token.assert_any_call(
        scope=fab_constant.SCOPE_FABRIC_DEFAULT
    )
    mock_fab_auth_instance.get_access_token.assert_any_call(
        scope=fab_constant.SCOPE_ONELAKE_DEFAULT
    )
    mock_fab_auth_instance.get_access_token.assert_any_call(
        scope=fab_constant.SCOPE_AZURE_DEFAULT
    )


def assert_prompt_cancelled(capsys):
    captured = capsys.readouterr()
    assert "Cancelled by user" in captured.out


def cancelled_prompt(*args, **kwargs):
    # Questionary shows this when the user aborts with Ctrl-C
    print(questionary.constants.DEFAULT_KBI_MESSAGE)
    return None


@pytest.fixture()
def mock_fab_auth():
    fab_auth_instance = FabAuth()
    with patch.multiple(
        fab_auth_instance,
        get_access_token=MagicMock(return_value="mocked_access_token"),
        get_tenant_id=MagicMock(return_value="mocked_tenant_id"),
        set_access_mode=MagicMock(),
        _set_broker_enabled=MagicMock(),
        set_tenant=MagicMock(),
        set_spn=MagicMock(),
        set_managed_identity=MagicMock(),
        logout=MagicMock(),
        # add more methods if needed
    ) as mocks:
        # mocks is a dictionary containing the mock objects for each method
        yield {"instance": fab_auth_instance, **mocks}


@pytest.fixture()
def mock_fab_context():
    fab_context_instance = Context()
    with patch.multiple(
        fab_context_instance,
        reset_context=MagicMock(),
        # add more methods if needed
    ) as mocks:
        yield {"instance": fab_context_instance, **mocks}


@pytest.fixture()
def mock_fab_state_config():
    fab_state_config_instance = fab_state_config
    with patch.multiple(fab_state_config_instance, set_config=MagicMock()) as mocks:
        yield {"instance": fab_state_config_instance, **mocks}
