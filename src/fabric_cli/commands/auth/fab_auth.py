# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

from argparse import Namespace
from typing import Any, Optional

from fabric_cli.core import fab_constant, fab_logger
from fabric_cli.core.fab_auth import FabAuth
from fabric_cli.core.fab_context import Context
from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.errors import ErrorMessages
from fabric_cli.utils import fab_mem_store as utils_mem_store
from fabric_cli.utils import fab_ui, fab_version_check


def init(args: Namespace) -> Any:
    auth_options = [
        "Interactive with a web browser",
        "Azure CLI (existing 'az login' session)",
        "Service principal authentication with secret",
        "Service principal authentication with certificate",
        "Service principal authentication with federated credential",
        "Managed identity authentication",
    ]

    _validate_azure_cli_auth_args(args)
    _validate_redirect_port_args(args)
    redirect_port = getattr(args, "redirect_port", None)

    utils_mem_store.clear_caches()

    # Clean up stale context files when logging in
    Context().cleanup_context_files(cleanup_all_stale=True, cleanup_current=False)

    if getattr(args, "azure_cli", False):
        FabAuth().set_access_mode("azure_cli")
        _acquire_default_access_tokens(FabAuth())
        Context().context = FabAuth().get_tenant()

    elif args.identity:
        FabAuth().set_access_mode("managed_identity")
        FabAuth().set_managed_identity(args.username)
        _acquire_default_access_tokens(FabAuth())
        Context().context = FabAuth().get_tenant()

    elif redirect_port is not None:
        auth = FabAuth()
        try:
            auth.set_access_mode("user", args.tenant, enable_broker=False)
            _acquire_default_access_tokens(auth, redirect_port=redirect_port)
        finally:
            auth._set_broker_enabled(True)
        Context().context = auth.get_tenant()

    elif any([args.username, args.password]):
        if not (
            all([args.username, args.tenant])
            and any([args.password, args.certificate, args.federated_token])
        ):
            raise FabricCLIError(
                "-u/--username and -t/--tenant all must be provided. -p/--password or --certificate must be provided.",
                fab_constant.ERROR_INVALID_INPUT,
            )
        else:
            FabAuth().set_access_mode("service_principal", args.tenant)
            if args.certificate:
                FabAuth().set_spn(
                    args.username, cert_path=args.certificate, password=args.password
                )
            elif args.password:
                FabAuth().set_spn(args.username, password=args.password)
            elif args.federated_token:
                FabAuth().set_spn(args.username, client_assertion=args.federated_token)
            _acquire_default_access_tokens(FabAuth())
            Context().context = FabAuth().get_tenant()
    else:
        selected_auth = fab_ui.prompt_select_item(
            "How would you like to authenticate Fabric CLI?", auth_options
        )
        # When user cancels the prompt, selected_auth will be None
        if selected_auth is None:
            return False

        try:
            if selected_auth == "Interactive with a web browser":
                FabAuth().set_access_mode("user", args.tenant)
                _acquire_default_access_tokens(FabAuth())
                Context().context = FabAuth().get_tenant()
            elif selected_auth.startswith("Azure CLI"):
                _validate_azure_cli_auth_args(args, azure_cli_selected=True)
                FabAuth().set_access_mode("azure_cli")
                _acquire_default_access_tokens(FabAuth())
                Context().context = FabAuth().get_tenant()
            elif selected_auth.startswith("Service principal authentication"):
                fab_logger.log_warning(
                    "Ensure tenant setting is enabled for Service Principal auth"
                )

                tenant_id = fab_ui.prompt_ask("Enter tenant ID:")
                if tenant_id is None:  # User pressed CTRL+C
                    return

                if tenant_id.strip() == "":
                    fab_ui.print_output_error(
                        FabricCLIError(
                            ErrorMessages.Auth.spn_auth_missing_tenant_id(),
                            fab_constant.ERROR_SPN_AUTH_MISSING,
                        ),
                        command=args.command,
                        output_format_type=args.output_format,
                    )
                    return

                client_id = fab_ui.prompt_ask("Enter client ID:")
                if client_id is None:  # User pressed CTRL+C
                    return

                if client_id.strip() == "":
                    fab_ui.print_output_error(
                        FabricCLIError(
                            ErrorMessages.Auth.spn_auth_missing_client_id(),
                            fab_constant.ERROR_SPN_AUTH_MISSING,
                        ),
                        command=args.command,
                        output_format_type=args.output_format,
                    )
                    return

                if selected_auth == "Service principal authentication with certificate":
                    cert_path = fab_ui.prompt_ask(
                        "Enter certificate path (PEM, PKCS12 formats):"
                    )
                    if cert_path is None:  # User pressed CTRL+C
                        return

                    if cert_path.strip() == "":
                        fab_ui.print_output_error(
                            FabricCLIError(
                                ErrorMessages.Auth.spn_auth_missing_cert_path(),
                                fab_constant.ERROR_SPN_AUTH_MISSING,
                            ),
                            command=args.command,
                            output_format_type=args.output_format,
                        )
                        return
                    cert_password = fab_ui.prompt_password(
                        "Enter certificate password (optional):"
                    )
                elif selected_auth == "Service principal authentication with secret":
                    cert_path = None
                    client_secret = fab_ui.prompt_password("Enter client secret:")
                    if client_secret is None:  # User pressed CTRL+C
                        return

                    if client_secret.strip() == "":
                        fab_ui.print_output_error(
                            FabricCLIError(
                                ErrorMessages.Auth.spn_auth_missing_client_secret(),
                                fab_constant.ERROR_SPN_AUTH_MISSING,
                            ),
                            command=args.command,
                            output_format_type=args.output_format,
                        )
                        return
                elif (
                    selected_auth
                    == "Service principal authentication with federated credential"
                ):
                    cert_path = None
                    client_secret = None
                    federated_token = fab_ui.prompt_password("Enter federated token:")
                    if federated_token is None:  # User pressed CTRL+C
                        return

                    if federated_token.strip() == "":
                        fab_ui.print_output_error(
                            FabricCLIError(
                                ErrorMessages.Auth.spn_auth_missing_federated_token(),
                                fab_constant.ERROR_SPN_AUTH_MISSING,
                            ),
                            command=args.command,
                            output_format_type=args.output_format,
                        )
                        return

                FabAuth().set_access_mode("service_principal", tenant_id)
                if cert_path:
                    FabAuth().set_spn(
                        client_id, cert_path=cert_path, password=cert_password
                    )
                elif client_secret:
                    FabAuth().set_spn(client_id, password=client_secret)
                elif federated_token:
                    FabAuth().set_spn(client_id, client_assertion=federated_token)
                _acquire_default_access_tokens(FabAuth())
                Context().context = FabAuth().get_tenant()
            elif selected_auth == "Managed identity authentication":
                fab_logger.log_warning(
                    "Ensure tenant setting is enabled for Service Principal auth"
                )
                client_id = fab_ui.prompt_ask(
                    "Enter client ID (only for User Assigned):"
                )

                if client_id is None:  # User pressed CTRL+C
                    return

                FabAuth().set_access_mode("managed_identity")
                FabAuth().set_managed_identity(client_id)
                _acquire_default_access_tokens(FabAuth())
                Context().context = FabAuth().get_tenant()

        except KeyboardInterrupt:
            # User cancelled the authentication process
            return False

    fab_version_check.check_and_notify_update()

    return True


def logout(args: Namespace) -> None:
    FabAuth().logout_session()

    fab_ui.print_output_format(args, message="Logged out of Fabric account")


def status(args: Namespace) -> None:
    auth = FabAuth()
    initial_identity_type = auth.get_identity_type()
    token_info_lookup_failed = False

    def __get_token_info(scope):
        nonlocal token_info_lookup_failed
        try:
            token = auth.get_access_token(scope, interactive_renew=False)
        except FabricCLIError as e:
            if e.status_code in [
                fab_constant.ERROR_UNAUTHORIZED,
                fab_constant.ERROR_AUTHENTICATION_FAILED,
            ]:
                token_info_lookup_failed = True
                return {}
            else:
                raise e
        if isinstance(token, str):
            token = token.encode()  # Ensure bytes type
        return _get_token_info_from_bearer_token(token) if token else {}

    token_info = __get_token_info(fab_constant.SCOPE_FABRIC_DEFAULT)

    def __mask_token(scope):
        try:
            token = auth.get_access_token(scope, interactive_renew=False)
        except FabricCLIError as e:
            if e.status_code in [
                fab_constant.ERROR_UNAUTHORIZED,
                fab_constant.ERROR_AUTHENTICATION_FAILED,
            ]:
                return "N/A"
            else:
                raise e
        if isinstance(token, str):
            token = token.encode()  # Ensure bytes type
        return (
            token[:4].decode() + "************************************"
            if token
            else "N/A"
        )

    fabric_secret = __mask_token(fab_constant.SCOPE_FABRIC_DEFAULT)
    storage_secret = __mask_token(fab_constant.SCOPE_ONELAKE_DEFAULT)
    azure_secret = __mask_token(fab_constant.SCOPE_AZURE_DEFAULT)

    identity_type = auth.get_identity_type()
    tenant_id = auth.get_tenant_id()

    # Refresh token information after identity drift failures, when the session
    # switches to environment-variable tokens or clears the Azure CLI identity
    refresh_token_info = token_info_lookup_failed and fabric_secret != "N/A"
    if refresh_token_info or (
        identity_type is None and initial_identity_type == "azure_cli"
    ):
        token_info = __get_token_info(fab_constant.SCOPE_FABRIC_DEFAULT)
        fabric_secret = __mask_token(fab_constant.SCOPE_FABRIC_DEFAULT)
        storage_secret = __mask_token(fab_constant.SCOPE_ONELAKE_DEFAULT)
        azure_secret = __mask_token(fab_constant.SCOPE_AZURE_DEFAULT)
        identity_type = auth.get_identity_type()
        tenant_id = auth.get_tenant_id()

    upn = token_info.get("upn") or "N/A"
    oid = token_info.get("oid") or "N/A"
    tid = token_info.get("tid", tenant_id) or "N/A"
    appid = token_info.get("appid") or "N/A"

    # Check login status
    is_logged_in = fabric_secret != "N/A"
    login_status = (
        "✓ Logged in to app.fabric.microsoft.com"
        if is_logged_in
        else "✗ Not logged in to app.fabric.microsoft.com"
    )
    fab_ui.print_grey(login_status)

    auth_data = {}
    if identity_type == "azure_cli":
        auth_data.update(
            {
                "authentication_mode": "Azure CLI",
                "azure_cli_session": "Available" if is_logged_in else "Unavailable",
            }
        )
    auth_data.update(
        {
            "logged_in": is_logged_in,
            "account": upn,
            "principal_id": oid,
            "tenant_id": tid,
            "app_id": appid,
            "token_fabric_powerbi": fabric_secret,
            "token_storage": storage_secret,
            "token_azure": azure_secret,
        }
    )
    fab_ui.print_output_format(args, data=auth_data, show_key_value_list=True)


# Utils
def _validate_azure_cli_auth_args(
    args: Namespace, azure_cli_selected: bool = False
) -> None:
    if not azure_cli_selected and not getattr(args, "azure_cli", False):
        return

    auth_args = {
        "identity": "--identity",
        "username": "--username",
        "password": "--password",
        "tenant": "--tenant",
        "certificate": "--certificate",
        "federated_token": "--federated-token",
    }
    incompatible = ["--azure-cli"] + [
        flag for attribute, flag in auth_args.items() if getattr(args, attribute, None)
    ]

    if len(incompatible) > 1:
        raise FabricCLIError(
            ErrorMessages.Auth.incompatible_authentication_arguments(incompatible),
            fab_constant.ERROR_INVALID_INPUT,
        )


def _validate_redirect_port_args(args: Namespace) -> None:
    redirect_port = getattr(args, "redirect_port", None)
    if redirect_port is None:
        return

    if not 1 <= redirect_port <= 65535:
        raise FabricCLIError(
            ErrorMessages.Auth.invalid_redirect_port(),
            fab_constant.ERROR_INVALID_INPUT,
        )

    boolean_auth_args = {
        "azure_cli": "--azure-cli",
        "identity": "--identity",
    }
    valued_auth_args = {
        "username": "--username",
        "password": "--password",
        "certificate": "--certificate",
        "federated_token": "--federated-token",
    }
    incompatible = (
        ["--redirect-port"]
        + [
            flag
            for attribute, flag in boolean_auth_args.items()
            if getattr(args, attribute, False)
        ]
        + [
            flag
            for attribute, flag in valued_auth_args.items()
            if getattr(args, attribute, None) is not None
        ]
    )
    if len(incompatible) > 1:
        raise FabricCLIError(
            ErrorMessages.Auth.incompatible_authentication_arguments(incompatible),
            fab_constant.ERROR_INVALID_INPUT,
        )


def _get_token_info_from_bearer_token(bearer_token: str) -> Optional[dict[str, str]]:
    return FabAuth()._get_claims_from_token(
        bearer_token, ["upn", "oid", "tid", "appid"]
    )


def _acquire_default_access_tokens(
    auth: FabAuth, redirect_port: Optional[int] = None
) -> None:
    scopes = [
        fab_constant.SCOPE_FABRIC_DEFAULT,
        fab_constant.SCOPE_ONELAKE_DEFAULT,
        fab_constant.SCOPE_AZURE_DEFAULT,
    ]
    for scope in scopes:
        if redirect_port is None:
            auth.get_access_token(scope=scope)
        else:
            auth.get_access_token(scope=scope, redirect_port=redirect_port)
