# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

import errno
import json
import os
import uuid
from binascii import hexlify
from typing import Any, NamedTuple, Optional

import jwt
import msal
import requests
from azure.identity import AzureCliCredential, CredentialUnavailableError
from cryptography import x509
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes, serialization
from msal_extensions import (
    FilePersistence,
    PersistedTokenCache,
    build_encrypted_persistence,
)

from fabric_cli.core import fab_constant as con
from fabric_cli.core import fab_logger
from fabric_cli.core import fab_state_config as config
from fabric_cli.core.fab_exceptions import FabricCLIError
from fabric_cli.core.hiearchy.fab_tenant import Tenant
from fabric_cli.errors import ErrorMessages
from fabric_cli.utils import fab_ui as utils_ui


class _JWTIdentityClaimsError(FabricCLIError):
    pass


def singleton(class_):
    instances = {}

    def getinstance(*args, **kwargs):
        if class_ not in instances:
            instances[class_] = class_(*args, **kwargs)
        return instances[class_]

    return getinstance


@singleton
class FabAuth:
    def __init__(self):
        # Auth file path
        self.auth_file = os.path.join(config.config_location(), "auth.json")
        self.cache_file = os.path.join(config.config_location(), "cache.bin")

        self.aad_public_key = None
        # Reset the auth info
        self.app: msal.ClientApplication = None
        self._enable_broker = True
        self._azure_cli_credential: Optional[AzureCliCredential] = None
        self._auth_info = {}

        # Load the auth info and environment variables
        self._load_auth()
        self._load_env()

    def _save_auth(self):
        from fabric_cli.utils.fab_secure_io import write_restricted_file

        write_restricted_file(self.auth_file, json.dumps(self._get_auth_info()))

    def _load_auth(self):
        if os.path.exists(self.auth_file) and os.stat(self.auth_file).st_size != 0:
            with open(self.auth_file, "r") as file:
                self._auth_info = json.load(file)
            # Migrate FAB_AUTH_MODE to IDENTITY_TYPE if it exists
            if con.FAB_AUTH_MODE in self._auth_info:
                self._auth_info[con.IDENTITY_TYPE] = self._auth_info[con.FAB_AUTH_MODE]
                del self._auth_info[con.FAB_AUTH_MODE]
                self._save_auth()

            # remove legacy fab authority key from auth.json as it is no longer used
            if con.FAB_AUTHORITY in self._auth_info:
                del self._auth_info[con.FAB_AUTHORITY]
                self._save_auth()  # Save changes after migration
        else:
            self._auth_info = {}

    def _validate_environment_variables(self):
        # We ignore the FAB_TENANT_ID since it can be used for a user to login in a different tenant through interactive login
        # and we don't want to block that.
        auth_env_vars = [
            "FAB_SPN_CLIENT_ID",
            "FAB_SPN_CLIENT_SECRET",
            "FAB_SPN_CERT_PATH",
            "FAB_SPN_FEDERATED_TOKEN",
            "FAB_SPN_CERT_PASSWORD",
            "FAB_MANAGED_IDENTITY",
        ]

        # Start the check if any of the auth env vars are set
        if any(var in os.environ for var in auth_env_vars):
            if "FAB_MANAGED_IDENTITY" in os.environ and os.environ[
                "FAB_MANAGED_IDENTITY"
            ].lower() in ["true", "1"]:
                # Managed Identity is set, password or cert path should not be set
                if any(
                    var in os.environ
                    for var in [
                        "FAB_SPN_CLIENT_SECRET",
                        "FAB_SPN_CERT_PATH",
                        "FAB_SPN_FEDERATED_TOKEN",
                    ]
                ):
                    raise FabricCLIError(
                        ErrorMessages.Auth.managed_identity_incompatible_vars(),
                        con.ERROR_AUTHENTICATION_FAILED,
                    )
            elif "FAB_SPN_CLIENT_ID" in os.environ:
                if "FAB_TENANT_ID" not in os.environ:
                    raise FabricCLIError(
                        ErrorMessages.Auth.tenant_id_env_var_required(),
                        con.ERROR_AUTHENTICATION_FAILED,
                    )
                # Xor check for FAB_SPN_CLIENT_SECRET and FAB_SPN_CERT_PATH and FAB_SPN_FEDERATED_TOKEN

                if (
                    ("FAB_SPN_CLIENT_SECRET" in os.environ)
                    == ("FAB_SPN_CERT_PATH" in os.environ)
                    == ("FAB_SPN_FEDERATED_TOKEN" in os.environ)
                ):
                    raise FabricCLIError(
                        ErrorMessages.Auth.spn_auth_missing_credential(),
                        con.ERROR_AUTHENTICATION_FAILED,
                    )

    def _load_env(self):
        # Validate the environment variables
        self._validate_environment_variables()

        if "FAB_TENANT_ID" in os.environ:
            tenant_id = os.environ["FAB_TENANT_ID"]
            self._verify_valid_guid_parameter(tenant_id, "FAB_TENANT_ID")
            # Preserve the saved identity loaded from auth.json until env var tokens are checked for drift
            if not self._preserve_env_var_token_identity():
                self.set_tenant(tenant_id)

        if "FAB_SPN_CLIENT_ID" in os.environ and "FAB_SPN_CLIENT_SECRET" in os.environ:
            client_id = os.environ["FAB_SPN_CLIENT_ID"]
            self._verify_valid_guid_parameter(client_id, "FAB_SPN_CLIENT_ID")
            self.set_spn(
                os.environ["FAB_SPN_CLIENT_ID"],
                os.environ["FAB_SPN_CLIENT_SECRET"],
            )
        elif "FAB_SPN_CLIENT_ID" in os.environ and "FAB_SPN_CERT_PATH" in os.environ:
            client_id = os.environ["FAB_SPN_CLIENT_ID"]
            self._verify_valid_guid_parameter(client_id, "FAB_SPN_CLIENT_ID")
            cert_path = os.environ["FAB_SPN_CERT_PATH"]
            self._verify_valid_cert_parameter(cert_path, "FAB_SPN_CERT_PATH")
            cert_password = os.environ.get("FAB_SPN_CERT_PASSWORD", None)
            self.set_spn(
                client_id,
                cert_path=cert_path,
                password=cert_password,
            )
        elif (
            "FAB_SPN_CLIENT_ID" in os.environ
            and "FAB_SPN_FEDERATED_TOKEN" in os.environ
        ):
            client_id = os.environ["FAB_SPN_CLIENT_ID"]
            self._verify_valid_guid_parameter(client_id, "FAB_SPN_CLIENT_ID")
            federated_token = os.environ["FAB_SPN_FEDERATED_TOKEN"]
            self.set_spn(client_id, client_assertion=federated_token)
        elif "FAB_MANAGED_IDENTITY" in os.environ and os.environ[
            "FAB_MANAGED_IDENTITY"
        ].lower() in ["true", "1"]:
            client_id = os.environ.get("FAB_SPN_CLIENT_ID", None)
            if client_id:
                self._verify_valid_guid_parameter(client_id, "FAB_SPN_CLIENT_ID")
            self.set_managed_identity(client_id)

    def _preserve_env_var_token_identity(self) -> bool:
        """Determine if the current identity should be preserved based on environment variable tokens configuration."""
        env_var_tokens_configured = (
            "FAB_TOKEN" in os.environ or "FAB_TOKEN_ONELAKE" in os.environ
        )
        alternate_auth_configured = "FAB_SPN_CLIENT_ID" in os.environ or os.environ.get(
            "FAB_MANAGED_IDENTITY", ""
        ).lower() in ("true", "1")
        alternate_identity_active = self.get_identity_type() in (
            "azure_cli",
            "service_principal",
            "managed_identity",
        )
        return (
            env_var_tokens_configured
            and not alternate_auth_configured
            and not alternate_identity_active
        )

    def _get_auth_property(self, key):
        return self._auth_info.get(key, None)

    def _get_auth_info(self):
        return self._auth_info

    def _set_auth_property(self, key, value):
        self._auth_info[key] = value
        self._save_auth()

    def _set_auth_properties(self, properties: dict):
        # Translate any dict values from binary to string
        decoded_properties = self._decode_dict_recursively(properties)
        # Update the auth info with the decoded properties
        self._auth_info.update(decoded_properties)
        self._save_auth()

    def _decode_dict_recursively(self, d: dict) -> dict:
        decoded_dict = {}
        for key, value in d.items():
            if isinstance(value, bytes):
                decoded_dict[key] = value.decode()
            elif isinstance(value, dict):
                decoded_dict[key] = json.dumps(self._decode_dict_recursively(value))
            else:
                decoded_dict[key] = value
        return decoded_dict

    def _get_persistence(self):
        from fabric_cli.utils.fab_secure_io import restrict_existing_file

        persistence = None
        try:
            persistence = build_encrypted_persistence(self.cache_file)
        except Exception as e:
            fab_logger.log_debug(f"Error using encrypted cache: {e}")

            if config.get_config(con.FAB_ENCRYPTION_FALLBACK_ENABLED) == "true":
                persistence = FilePersistence(self.cache_file)
            else:
                raise FabricCLIError(
                    ErrorMessages.Auth.encrypted_cache_error(),
                    con.ERROR_ENCRYPTION_FAILED,
                )
        finally:
            restrict_existing_file(self.cache_file)

        return persistence

    def _get_app(self) -> msal.ClientApplication:
        if self.app is None:
            persistence = self._get_persistence()
            self.cache = PersistedTokenCache(persistence)

            if self.get_identity_type() == "managed_identity":
                client_id = self._get_auth_property(con.FAB_SPN_CLIENT_ID)
                if client_id:
                    managed_identity = msal.UserAssignedManagedIdentity(
                        client_id=client_id
                    )
                else:
                    managed_identity = msal.SystemAssignedManagedIdentity()

                self.app = msal.ManagedIdentityClient(
                    managed_identity,
                    http_client=requests.Session(),
                    token_cache=self.cache,
                )
                self._set_auth_properties(
                    {
                        con.IDENTITY_TYPE: "managed_identity",
                    }
                )
            elif self.get_identity_type() == "service_principal":
                self.app = msal.ConfidentialClientApplication(
                    client_id=self._get_auth_property(con.FAB_SPN_CLIENT_ID),
                    authority=self._get_authority_url(),
                    token_cache=self.cache,
                )
                self._set_auth_properties(
                    {
                        con.IDENTITY_TYPE: "service_principal",
                    }
                )
            elif self.get_identity_type() == "user":
                # Load the cache into the MSAL application
                self.app = msal.PublicClientApplication(
                    client_id=con.AUTH_DEFAULT_CLIENT_ID,
                    authority=self._get_authority_url(),
                    token_cache=self.cache,
                    enable_broker_on_windows=self._enable_broker,
                    enable_broker_on_mac=self._enable_broker,
                )
                self._set_auth_properties(
                    {
                        con.IDENTITY_TYPE: "user",
                    }
                )
        return self.app

    def _get_access_token_from_env_vars_if_exist(self, scope):
        if "FAB_TOKEN" in os.environ and "FAB_TOKEN_ONELAKE" in os.environ:
            self._validate_env_var_token_identity()
            match scope:
                case con.SCOPE_FABRIC_DEFAULT:
                    # this call will validate the token we got from the env var
                    self._decode_jwt_token(
                        os.environ["FAB_TOKEN"], con.FABRIC_TOKEN_AUDIENCE
                    )
                    return os.environ["FAB_TOKEN"]
                case con.SCOPE_ONELAKE_DEFAULT:
                    # this call will validate the token we got from the env var
                    self._decode_jwt_token(
                        os.environ["FAB_TOKEN_ONELAKE"], con.ONELAKE_TOKEN_AUDIENCE
                    )
                    return os.environ["FAB_TOKEN_ONELAKE"]
                case con.SCOPE_AZURE_DEFAULT:
                    if "FAB_TOKEN_AZURE" not in os.environ:
                        raise FabricCLIError(
                            ErrorMessages.Auth.azure_token_required(),
                            con.ERROR_AUTHENTICATION_FAILED,
                        )
                    # this call will validate the token we got from the env var
                    self._decode_jwt_token(
                        os.environ["FAB_TOKEN_AZURE"], con.AZURE_TOKEN_AUDIENCE
                    )
                    return os.environ["FAB_TOKEN_AZURE"]
                case _:
                    raise FabricCLIError(
                        ErrorMessages.Auth.invalid_scope(scope),
                        status_code=con.ERROR_AUTHENTICATION_FAILED,
                    )

        elif "FAB_TOKEN" in os.environ or "FAB_TOKEN_ONELAKE" in os.environ:
            raise FabricCLIError(
                ErrorMessages.Auth.both_fab_and_onelake_tokens_required(),
                status_code=con.ERROR_AUTHENTICATION_FAILED,
            )

        return None

    def _validate_env_var_token_identity(self) -> None:
        token_variables = (
            ("FAB_TOKEN", con.FABRIC_TOKEN_AUDIENCE),
            ("FAB_TOKEN_ONELAKE", con.ONELAKE_TOKEN_AUDIENCE),
            ("FAB_TOKEN_AZURE", con.AZURE_TOKEN_AUDIENCE),
        )
        configured_tenant = os.environ.get("FAB_TENANT_ID")
        identities = set()

        for variable, audience in token_variables:
            token = os.environ.get(variable)
            if token is None:
                continue

            # Skip expiry while comparing identities; the selected token is fully validated when returned
            try:
                claims = self._decode_jwt_token(token, audience, verify_exp=False)
            except _JWTIdentityClaimsError:
                self.logout_session()
                raise FabricCLIError(
                    ErrorMessages.Auth.invalid_env_var_token(variable),
                    con.ERROR_AUTHENTICATION_FAILED,
                )
            tenant_id = claims["tid"]
            object_id = claims["oid"]
            identities.add((tenant_id.lower(), object_id.lower()))

        # Check for identity drift across tokens and against the configured tenant, if set
        token_tenant, token_principal = next(iter(identities))
        if len(identities) > 1 or (
            configured_tenant and configured_tenant.lower() != token_tenant.lower()
        ):
            self.logout_session()
            raise FabricCLIError(
                ErrorMessages.Auth.env_var_token_identity_drift(),
                con.ERROR_AUTHENTICATION_FAILED,
            )

        # Check for identity drift between the token and the active authenticated session
        session_tenant, session_principal = self._get_active_session_identity()
        # Recover a missing principal only for a restored user session
        if (
            self.get_identity_type() == "user"
            and session_tenant == token_tenant
            and not session_principal
            and not self._recover_session_principal()
        ):
            self.logout_session()
            raise FabricCLIError(
                ErrorMessages.Auth.session_identity_recovery_failed(),
                con.ERROR_AUTHENTICATION_FAILED,
            )
        _, session_principal = self._get_active_session_identity()
        # Reject tokens that do not match the active session identity
        if (session_tenant and session_tenant != token_tenant) or (
            session_principal and session_principal != token_principal
        ):
            self.logout_session()
            raise FabricCLIError(
                ErrorMessages.Auth.env_var_token_session_identity_drift(),
                con.ERROR_AUTHENTICATION_FAILED,
            )

        # Pin the authentication tokens identity as the baseline on first use so
        # that any later identity change is detected as drift on the next command
        baseline: dict[str, str] = {}
        if self.get_tenant_id() is None:
            baseline[con.FAB_TENANT_ID] = token_tenant
        if self._get_auth_property(con.FAB_PRINCIPAL_ID) is None:
            baseline[con.FAB_PRINCIPAL_ID] = token_principal
        if baseline:
            self._set_auth_properties(baseline)
            from fabric_cli.core.fab_context import Context

            # Refresh navigation context to match the pinned identity
            Context().context = self.get_tenant()

    def _get_active_session_identity(self) -> tuple[Optional[str], Optional[str]]:
        """Return the ``(tenant_id, principal_id)`` recorded for the currently authenticated session."""
        tenant_id = self.get_tenant_id()
        principal_id = self._get_auth_property(con.FAB_PRINCIPAL_ID)
        return (
            tenant_id.lower() if tenant_id else None,
            principal_id.lower() if principal_id else None,
        )

    def _record_user_principal(self, token: Optional[dict], account=None) -> None:
        """Record the user's principal ID for session identity checks."""
        if not isinstance(token, dict):
            return
        principal_id = None
        claims = token.get("id_token_claims")
        if isinstance(claims, dict):
            principal_id = claims.get("oid")
        if not principal_id and isinstance(account, dict):
            principal_id = account.get("local_account_id")
        if isinstance(principal_id, str) and principal_id:
            self._set_auth_property(con.FAB_PRINCIPAL_ID, principal_id)

    def _recover_session_principal(self) -> bool:
        """Recover a restored session's principal ID for identity comparison."""
        if self._get_auth_property(con.FAB_PRINCIPAL_ID) is not None:
            return True
        if self.get_identity_type() != "user":
            return False
        try:
            accounts = self._get_app().get_accounts()
        except Exception as e:
            fab_logger.log_debug(f"Unable to recover cached principal: {e}")
            return False
        if not accounts:
            return False
        account = self._select_cached_account(accounts)
        principal_id = (
            account.get("local_account_id") if isinstance(account, dict) else None
        )
        if isinstance(principal_id, str) and principal_id:
            self._set_auth_property(con.FAB_PRINCIPAL_ID, principal_id)
            return True
        return False

    def _select_cached_account(self, accounts: list):
        """Select the cached account whose realm matches the session tenant."""
        session_tenant = self.get_tenant_id()
        if session_tenant:
            session_tenant = session_tenant.lower()
            for account in accounts:
                if not isinstance(account, dict):
                    continue
                account_tenant = (account.get("realm") or "").lower()
                if account_tenant and account_tenant == session_tenant:
                    return account
        return accounts[0]

    def get_tenant(self):
        return Tenant(
            name=self.get_tenant_name(),
            id=self.get_tenant_id(),
        )

    def get_tenant_name(self):
        return "Unknown"

    def get_tenant_id(self):
        return self._get_auth_property(con.FAB_TENANT_ID)

    def get_identity_type(self):
        return self._get_auth_property(con.IDENTITY_TYPE)

    def validate_azure_cli_identity(self) -> None:
        """Validate the current Azure CLI identity when that mode is active."""
        if self.get_identity_type() == "azure_cli":
            self.get_access_token(con.SCOPE_FABRIC_DEFAULT, interactive_renew=False)

    def validate_command_identity(self) -> None:
        """Validate identity before an interactive command uses cached state."""
        identity_type = self.get_identity_type()
        if identity_type == "azure_cli":
            self.validate_azure_cli_identity()
            return
        if identity_type in ("service_principal", "managed_identity"):
            return

        has_fabric_token = "FAB_TOKEN" in os.environ
        has_onelake_token = "FAB_TOKEN_ONELAKE" in os.environ
        if has_fabric_token and has_onelake_token:
            self._validate_env_var_token_identity()
        elif has_fabric_token or has_onelake_token:
            raise FabricCLIError(
                ErrorMessages.Auth.both_fab_and_onelake_tokens_required(),
                con.ERROR_AUTHENTICATION_FAILED,
            )

    def _set_broker_enabled(self, enable_broker: bool) -> None:
        if enable_broker != self._enable_broker:
            self.app = None
            self._enable_broker = enable_broker

    def set_access_mode(
        self,
        mode: str,
        tenant_id: Optional[str] = None,
        enable_broker: bool = True,
    ) -> None:
        """Set the authentication mode and browser broker preference."""
        if mode not in con.AUTH_KEYS[con.IDENTITY_TYPE]:
            raise FabricCLIError(
                ErrorMessages.Auth.invalid_identity_type(
                    mode, con.AUTH_KEYS[con.IDENTITY_TYPE]
                ),
                status_code=con.ERROR_INVALID_ACCESS_MODE,
            )
        if mode != self.get_identity_type():
            self.logout()
        elif mode == "azure_cli":
            # Clear the baseline so an explicit re-login establishes the
            # current Azure CLI identity instead of reporting identity drift
            self._clear_azure_cli_identity_baseline()
        if tenant_id and self.get_tenant_id() != tenant_id:
            self.set_tenant(tenant_id)
        if mode == "user":
            self._set_broker_enabled(enable_broker)
        self._set_auth_property(con.IDENTITY_TYPE, mode)

    def set_tenant(self, tenant_id):
        if tenant_id is not None:
            current_tenant_id = self.get_tenant_id()
            if current_tenant_id is not None and current_tenant_id != tenant_id:
                fab_logger.log_warning(
                    f"Tenant ID already set to {current_tenant_id}."
                    + f" Logout done and Tenant ID set to {tenant_id}."
                )
                self.logout()

            self._set_auth_properties(
                {
                    con.FAB_TENANT_ID: tenant_id,
                }
            )

    def set_spn(self, client_id, password=None, cert_path=None, client_assertion=None):
        persistence = self._get_persistence()
        self.cache = PersistedTokenCache(persistence)

        if cert_path:
            credential = self._parse_certificate(cert_path, password)
        elif client_assertion:
            credential = {
                "client_assertion": client_assertion,
            }
        else:
            credential = password

        self.app = msal.ConfidentialClientApplication(
            client_id=client_id,
            client_credential=credential,
            authority=self._get_authority_url(),
            token_cache=self.cache,
        )
        # if the client ID and secret are set and are different, then clear the existing tokens
        if (
            self._get_auth_property(con.FAB_SPN_CLIENT_ID) is not None
            and self._get_auth_property(con.FAB_SPN_CLIENT_ID) != client_id
        ):
            fab_logger.log_warning(
                f"Client ID already set to {self._get_auth_property(con.FAB_SPN_CLIENT_ID)}. Overwriting with {client_id} and clearing the existing auth tokens"
            )
            self.logout()

        auth_properties = {
            con.FAB_SPN_CLIENT_ID: client_id,
            con.IDENTITY_TYPE: "service_principal",
        }
        self._set_auth_properties(auth_properties)

    def set_managed_identity(self, client_id=None):
        persistence = self._get_persistence()
        self.cache = PersistedTokenCache(persistence)
        if client_id:
            managed_identity = msal.UserAssignedManagedIdentity(client_id=client_id)
        else:
            managed_identity = msal.SystemAssignedManagedIdentity()

        self.app = self.app = msal.ManagedIdentityClient(
            managed_identity, http_client=requests.Session(), token_cache=self.cache
        )
        # if the client ID and secret are set and are different, then clear the existing tokens
        if (
            self._get_auth_property(con.FAB_SPN_CLIENT_ID) is not None
            and self._get_auth_property(con.FAB_SPN_CLIENT_ID) != client_id
        ):
            fab_logger.log_warning(
                f"Client ID already set to {self._get_auth_property(con.FAB_SPN_CLIENT_ID)}. Overwriting with {client_id} and clearing the existing auth tokens"
            )
            self.logout()
        self._set_auth_properties(
            {
                con.FAB_SPN_CLIENT_ID: client_id,
                con.IDENTITY_TYPE: "managed_identity",
            }
        )

    def _acquire_token_from_azure_cli(self, scope: list[str]) -> dict:
        """Acquire a token and validate its identity against the stored baseline.

        Records the tenant and principal on first use. If either identity later
        changes, logs out and clears cached Fabric CLI state.
        """
        from azure.core.exceptions import (
            ClientAuthenticationError,
            HttpResponseError,
            ServiceRequestError,
            ServiceResponseError,
        )

        try:
            # Create singleton credential — inherit Azure CLI context
            if self._azure_cli_credential is None:
                self._azure_cli_credential = AzureCliCredential()
            # AzureCliCredential.get_token expects scopes as positional args
            azure_token = self._azure_cli_credential.get_token(scope[0])

            # Extract claims from the acquired token to determine the current Azure CLI identity
            claims = self._decode_jwt_token(azure_token.token)
            self._check_azure_cli_identity(claims)

            token_result = {
                "access_token": azure_token.token,
                "expires_on": azure_token.expires_on,
            }
            return token_result
        except CredentialUnavailableError:
            raise FabricCLIError(
                ErrorMessages.Auth.azure_cli_not_available(),
                status_code=con.ERROR_AUTHENTICATION_FAILED,
            )
        except FabricCLIError:
            raise
        except (
            ClientAuthenticationError,
            HttpResponseError,
            ServiceRequestError,
            ServiceResponseError,
        ) as e:
            # Azure SDK exceptions are pre-sanitized; safe to include their message
            raise FabricCLIError(
                ErrorMessages.Auth.azure_cli_auth_failed(str(e)),
                status_code=con.ERROR_AUTHENTICATION_FAILED,
            )
        except Exception:
            # Unknown exceptions get a safe generic message — never leak raw details
            raise FabricCLIError(
                ErrorMessages.Auth.azure_cli_auth_failed(
                    ErrorMessages.Auth.azure_cli_token_acquisition_failed()
                ),
                status_code=con.ERROR_AUTHENTICATION_FAILED,
            )

    def _check_azure_cli_identity(self, claims: dict) -> None:
        """Records Azure CLI tenant and principal IDs and rejects identity drift."""
        from fabric_cli.core.fab_context import Context

        # Get the tenant and principal IDs from the claims
        tenant_id = claims.get("tid")
        principal_id = claims.get("oid")

        if tenant_id is None or principal_id is None:
            raise FabricCLIError(
                ErrorMessages.Auth.azure_cli_identity_claims_missing(),
                status_code=con.ERROR_AUTHENTICATION_FAILED,
            )

        # Get the current tenant and principal IDs from the auth context
        current_tenant_id = self.get_tenant_id()
        current_principal_id = self._get_auth_property(con.FAB_PRINCIPAL_ID)

        # Determine if there is an identity drift (tenant or principal)
        tenant_drifted = (
            current_tenant_id is not None and tenant_id != current_tenant_id
        )
        principal_drifted = (
            current_principal_id is not None and principal_id != current_principal_id
        )
        # If any drift is detected, set the changed identity description
        if tenant_drifted or principal_drifted:
            if tenant_drifted and principal_drifted:
                changed_identity = "Tenant ID and Principal ID"
            elif tenant_drifted:
                changed_identity = "Tenant ID"
            else:
                changed_identity = "Principal ID"
            fab_logger.log_warning(f"Change detected in Azure CLI {changed_identity}")

            # Logout and clear identity-bound state before raising an error
            self.logout_session()
            # Raise an error to stop the current operation upon detecting identity drift
            raise FabricCLIError(
                ErrorMessages.Auth.azure_cli_identity_changed(),
                status_code=con.ERROR_AUTHENTICATION_FAILED,
            )

        # Record the initial Azure CLI identity as the baseline for future drift checks
        auth_properties: dict[str, str] = {}

        if current_tenant_id is None:
            auth_properties[con.FAB_TENANT_ID] = tenant_id
        if current_principal_id is None:
            auth_properties[con.FAB_PRINCIPAL_ID] = principal_id
        if auth_properties:
            self._set_auth_properties(auth_properties)
            Context().context = self.get_tenant()

    def _clear_azure_cli_identity_baseline(self):
        self._auth_info.pop(con.FAB_TENANT_ID, None)
        self._auth_info.pop(con.FAB_PRINCIPAL_ID, None)
        self._azure_cli_credential = None
        self._save_auth()

    def print_auth_info(self):
        utils_ui.print_grey(json.dumps(self._get_auth_info(), indent=2))

    def _is_token_defined(self, scope):
        match scope:
            case con.SCOPE_FABRIC_DEFAULT:
                return con.FAB_TOKEN in self._get_auth_info()
            case con.SCOPE_ONELAKE_DEFAULT:
                return con.FAB_TOKEN_ONELAKE in self._get_auth_info()
            case con.SCOPE_AZURE_DEFAULT:
                return con.FAB_TOKEN_AZURE in self._get_auth_info()
            case _:
                raise FabricCLIError(
                    ErrorMessages.Auth.invalid_scope(scope),
                    status_code=con.ERROR_AUTHENTICATION_FAILED,
                )

    def acquire_token(
        self,
        scope: list[str],
        interactive_renew: bool = True,
        redirect_port: Optional[int] = None,
    ) -> dict[str, Any]:
        """
        Core MSAL token acquisition method that returns the full MSAL result.

        This method contains the common authentication logic shared between
        get_access_token and msal_bridge.get_token. It performs no validation
        on scopes - callers are responsible for their own validation needs.

        Args:
            scope: The scopes for which to request the token
            interactive_renew: Whether to allow interactive authentication for user flows
            redirect_port: Fixed local callback port for interactive browser authentication
                when user mode has been configured with platform brokers disabled

        Returns:
            Full MSAL result dictionary containing access_token, expires_on, etc.

        Raises:
            FabricCLIError: When token acquisition fails
        """
        from fabric_cli.utils.fab_secure_io import restrict_existing_file

        try:
            token = None
            identity_type = self.get_identity_type()

            if identity_type == "service_principal":
                token = self._get_app().acquire_token_for_client(scopes=scope)

            elif identity_type == "managed_identity":
                # remove the .default from the scope
                resource = scope[0].replace("/.default", "")
                try:
                    token = self._get_app().acquire_token_for_client(resource=resource)

                except ConnectionError:
                    raise FabricCLIError(
                        ErrorMessages.Auth.managed_identity_connection_failed(),
                        status_code=con.ERROR_AUTHENTICATION_FAILED,
                    )
                except Exception:
                    raise FabricCLIError(
                        ErrorMessages.Auth.managed_identity_token_failed(),
                        status_code=con.ERROR_AUTHENTICATION_FAILED,
                    )
            elif identity_type == "azure_cli":
                token = self._acquire_token_from_azure_cli(scope)
            else:
                env_var_token = self._get_access_token_from_env_vars_if_exist(scope)
                if env_var_token:
                    token = {
                        "access_token": env_var_token,
                    }
                elif identity_type == "user":
                    # Use the cache to get the token
                    accounts = self._get_app().get_accounts()
                    account = None
                    if accounts:
                        account = accounts[0]
                    token = self._get_app().acquire_token_silent(
                        scopes=scope, account=account
                    )

                    if token is None and interactive_renew:
                        interactive_args = {
                            "scopes": scope,
                            "prompt": "select_account",
                            "parent_window_handle": msal.PublicClientApplication.CONSOLE_WINDOW_HANDLE,
                        }
                        if redirect_port is not None:
                            interactive_args["port"] = redirect_port
                        try:
                            token = self._get_app().acquire_token_interactive(
                                **interactive_args
                            )
                        except (OSError, ValueError) as error:
                            is_bind_error = isinstance(
                                error, OSError
                            ) and error.errno in (
                                errno.EADDRINUSE,
                                errno.EACCES,
                            )
                            context = error.__context__
                            is_wrapped_bind_error = (
                                isinstance(error, ValueError)
                                and isinstance(context, OSError)
                                and context.errno in (errno.EADDRINUSE, errno.EACCES)
                            )
                            if redirect_port is not None and (
                                is_bind_error or is_wrapped_bind_error
                            ):
                                raise FabricCLIError(
                                    ErrorMessages.Auth.redirect_port_unavailable(
                                        redirect_port
                                    ),
                                    status_code=con.ERROR_AUTHENTICATION_FAILED,
                                ) from error
                            raise
                        if token is not None and "id_token_claims" in token:
                            claims = token.get("id_token_claims")
                            self.set_tenant(claims["tid"])

                    # Record the principal for both silent and interactive acquisition
                    if token is not None and not token.get("error"):
                        self._record_user_principal(token, account)

            if token and token.get("error"):
                fab_logger.log_debug(
                    f"Error in get token: {token.get('error_description')}"
                )
                raise FabricCLIError(
                    ErrorMessages.Auth.token_acquisition_failed(),
                    status_code=con.ERROR_AUTHENTICATION_FAILED,
                )
            if token is None or not token.get("access_token"):
                raise FabricCLIError(
                    ErrorMessages.Auth.access_token_error(),
                    status_code=con.ERROR_AUTHENTICATION_FAILED,
                )

            return token
        finally:
            restrict_existing_file(self.cache_file)

    def get_access_token(
        self,
        scope: list[str],
        interactive_renew: bool = True,
        redirect_port: Optional[int] = None,
    ) -> str | None:
        """
        Get an access token string for the specified scopes.

        This method maintains the existing CLI API - returns just the token string
        for backward compatibility. Uses the shared acquire_token method internally.

        Args:
            scope: The scopes for which to request the token
            interactive_renew: Whether to allow interactive authentication for user flows
            redirect_port: Fixed local callback port for interactive browser authentication
                when user mode has been configured with platform brokers disabled

        Returns:
            Access token string or None if acquisition fails

        Raises:
            FabricCLIError: When token acquisition fails
        """
        token_result = self.acquire_token(scope, interactive_renew, redirect_port)
        return token_result.get("access_token", None)

    def logout(self):
        self._auth_info = {}

        self.app = None
        self._enable_broker = True

        # Clear Azure CLI state
        self._azure_cli_credential = None

        if os.path.exists(self.cache_file):
            os.remove(self.cache_file)

        self._save_auth()

        # Reset to default values
        config.set_config(
            con.FAB_CACHE_ENABLED, con.CONFIG_DEFAULT_VALUES[con.FAB_CACHE_ENABLED]
        )
        config.set_config(
            con.FAB_DEBUG_ENABLED, con.CONFIG_DEFAULT_VALUES[con.FAB_DEBUG_ENABLED]
        )
        config.set_config(
            con.FAB_SHOW_HIDDEN, con.CONFIG_DEFAULT_VALUES[con.FAB_SHOW_HIDDEN]
        )
        config.set_config(
            con.FAB_JOB_CANCEL_ONTIMEOUT,
            con.CONFIG_DEFAULT_VALUES[con.FAB_JOB_CANCEL_ONTIMEOUT],
        )
        config.set_config(
            con.FAB_DEFAULT_OPEN_EXPERIENCE,
            con.CONFIG_DEFAULT_VALUES[con.FAB_DEFAULT_OPEN_EXPERIENCE],
        )

        # Reset settings
        config.set_config(con.FAB_LOCAL_DEFINITION_LABELS, "")
        config.set_config(con.FAB_DEFAULT_CAPACITY, "")
        config.set_config(con.FAB_DEFAULT_CAPACITY_ID, "")

        # Reset Azure settings
        config.set_config(con.FAB_DEFAULT_AZ_SUBSCRIPTION_ID, "")
        config.set_config(con.FAB_DEFAULT_AZ_ADMIN, "")
        config.set_config(con.FAB_DEFAULT_AZ_RESOURCE_GROUP, "")
        config.set_config(con.FAB_DEFAULT_AZ_LOCATION, "")

    def logout_session(self) -> None:
        from fabric_cli.core.fab_context import Context
        from fabric_cli.utils import fab_mem_store

        self.logout()

        # Clear cache and context including current and stale context files
        fab_mem_store.clear_caches()
        Context().reset_context()

    def get_token_claims(
        self, scope: list[str], claim_names: list[str]
    ) -> Optional[dict[str, str]]:
        token = self.get_access_token(scope, interactive_renew=False)
        return self._get_claims_from_token(token, claim_names)

    def _fetch_public_key_from_aad(self, token):
        jwks_url = f"{self._get_authority_url()}/discovery/v2.0/keys"
        jwks = requests.get(jwks_url, timeout=con.AAD_JWKS_TIMEOUT_SECONDS).json()
        unverified_header = jwt.get_unverified_header(token)
        public_keys = {}
        for jwk in jwks["keys"]:
            kid = jwk["kid"]
            public_keys[kid] = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(jwk))
        key = public_keys.get(unverified_header["kid"])
        if key is None:
            raise FabricCLIError(
                ErrorMessages.Auth.public_key_not_found(),
                con.ERROR_AUTHENTICATION_FAILED,
            )
        return key

    def _decode_jwt_token(self, token, expected_audience=None, verify_exp=True):
        decode_options = {
            "verify_aud": expected_audience is not None,
            "verify_exp": verify_exp,
        }
        # Try using the cached public key if available
        if self.aad_public_key is not None:
            try:
                payload = jwt.decode(
                    token,
                    key=self.aad_public_key,
                    algorithms=["RS256"],
                    audience=expected_audience,
                    options=decode_options,
                )
                if not payload.get("tid") or not payload.get("oid"):
                    fab_logger.log_debug(
                        "JWT token is missing required identity claims 'tid' or 'oid'"
                    )
                    raise _JWTIdentityClaimsError(
                        ErrorMessages.Auth.jwt_identity_claims_missing(),
                        con.ERROR_AUTHENTICATION_FAILED,
                    )
                return payload
            except _JWTIdentityClaimsError:
                raise
            except Exception as e:
                fab_logger.log_debug(
                    f"JWT decode error with cached key: {e}. Fetching new key..."
                )
        try:
            key = self._fetch_public_key_from_aad(token)
            payload = jwt.decode(
                token,
                key=key,
                algorithms=["RS256"],
                audience=expected_audience,
                options=decode_options,
            )
        except Exception as e:
            fab_logger.log_debug(f"JWT decode error: {e}")
            raise FabricCLIError(
                ErrorMessages.Auth.jwt_decode_failed(),
                con.ERROR_AUTHENTICATION_FAILED,
            )
        # Cache the new key for future use
        self.aad_public_key = key
        if not payload.get("tid") or not payload.get("oid"):
            fab_logger.log_debug(
                "JWT token is missing required identity claims 'tid' or 'oid'"
            )
            raise _JWTIdentityClaimsError(
                ErrorMessages.Auth.jwt_identity_claims_missing(),
                con.ERROR_AUTHENTICATION_FAILED,
            )
        return payload

    def _get_claims_from_token(self, token, claim_names) -> Optional[dict[str, str]]:
        """Get multiple claims from the token with a single decode operation"""
        payload = self._decode_jwt_token(token)
        claims = {
            claim_name: payload.get(claim_name)
            for claim_name in claim_names
            if payload.get(claim_name) is not None
        }
        return claims or None

    @staticmethod
    def _verify_valid_guid_parameter(parameter_value, parameter_name):
        try:
            uuid.UUID(parameter_value)
        except ValueError:
            raise FabricCLIError(
                ErrorMessages.Common.invalid_guid(parameter_name),
                status_code=con.ERROR_INVALID_GUID,
            )

    @staticmethod
    def _verify_valid_cert_parameter(parameter_value, parameter_name):
        if not os.path.exists(parameter_value):
            raise FabricCLIError(
                ErrorMessages.Auth.invalid_cert_path(parameter_name),
                status_code=con.ERROR_INVALID_CERTIFICATE_PATH,
            )
        if not os.path.isfile(parameter_value):
            raise FabricCLIError(
                ErrorMessages.Auth.invalid_cert_path(parameter_name),
                status_code=con.ERROR_INVALID_CERTIFICATE_PATH,
            )
        if (
            not parameter_value.endswith(".pem")
            and not parameter_value.endswith(".pfx")
            and not parameter_value.endswith(".p12")
        ):
            raise FabricCLIError(
                ErrorMessages.Auth.invalid_cert_format(parameter_name),
                status_code=con.ERROR_INVALID_CERTIFICATE,
            )

    @staticmethod
    def _verify_jwt_token(token: str, verify_signature: bool = False) -> None:
        try:
            jwt.decode(
                token,
                options={"verify_signature": verify_signature},
            )
        except jwt.InvalidTokenError:
            raise FabricCLIError(
                ErrorMessages.Auth.invalid_jwt_token(),
                status_code=con.ERROR_AUTHENTICATION_FAILED,
            )

    def _parse_certificate(
        self, cert_file_path: str, password: str | None = None
    ) -> dict:
        """
        Parses a certificate file and returns its content as a json with three properties: private_key, thumbprint, passphrase.
        Ref: https://learn.microsoft.com/en-us/python/api/msal/msal.application.confidentialclientapplication?view=msal-py-latest
        :param cert_file_path: Path to the certificate file.
        :return: Content of the certificate file as a dict.
        """
        try:
            with open(cert_file_path, "rb") as cert_file:
                cert_content = cert_file.read()
                if cert_file_path.endswith(".pfx") or cert_file_path.endswith(".p12"):
                    # PKCS12 format
                    cert = self._load_pkcs12_certificate(
                        cert_content, password.encode() if password else None
                    )
                elif cert_file_path.endswith(".pem"):
                    # PEM format
                    cert = self._load_pem_certificate(
                        cert_content, password.encode() if password else None
                    )
                else:
                    raise FabricCLIError(
                        ErrorMessages.Auth.invalid_cert_file_format(),
                        con.ERROR_INVALID_CERTIFICATE,
                    )
                client_credential = {
                    "private_key": cert.pem_bytes,
                    "thumbprint": hexlify(cert.fingerprint).decode("utf-8"),
                }
                return client_credential
        except Exception as e:
            raise FabricCLIError(
                ErrorMessages.Auth.cert_read_failed(str(e)),
                con.ERROR_INVALID_CERTIFICATE,
            )

    _Cert = NamedTuple(
        "_Cert", [("pem_bytes", bytes), ("private_key", "Any"), ("fingerprint", bytes)]
    )

    def _load_pem_certificate(
        self, certificate_data: bytes, password: Optional[bytes] = None
    ) -> _Cert:
        private_key = serialization.load_pem_private_key(
            certificate_data, password, backend=default_backend()
        )
        cert = x509.load_pem_x509_certificate(certificate_data, default_backend())
        fingerprint = cert.fingerprint(
            hashes.SHA1()  # CodeQL [SM02167] SHA‑1 thumbprint is only a certificate identifier required by MSAL/Microsoft Entra, not a cryptographic operation
        )
        return self._Cert(certificate_data, private_key, fingerprint)

    def _load_pkcs12_certificate(
        self, certificate_data: bytes, password: Optional[bytes] = None
    ) -> _Cert:
        from cryptography.hazmat.primitives.serialization import (
            Encoding,
            NoEncryption,
            PrivateFormat,
            pkcs12,
        )

        try:
            private_key, cert, additional_certs = pkcs12.load_key_and_certificates(
                certificate_data, password, backend=default_backend()
            )
        except ValueError as ex:
            # mentioning PEM here because we raise this error when certificate_data is garbage
            raise ValueError(
                "Failed to deserialize certificate in PEM or PKCS12 format"
            ) from ex
        if not private_key:
            raise ValueError("The certificate must include its private key")
        if not cert:
            raise ValueError(
                "Failed to deserialize certificate in PEM or PKCS12 format"
            )

        # This serializes the private key without any encryption it may have had. Doing so doesn't violate security
        # boundaries because this representation of the key is kept in memory. We already have the key and its
        # password, if any, in memory.
        key_bytes = private_key.private_bytes(
            Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()
        )
        pem_sections = [key_bytes] + [
            c.public_bytes(Encoding.PEM) for c in [cert] + additional_certs
        ]
        pem_bytes = b"".join(pem_sections)

        fingerprint = cert.fingerprint(
            hashes.SHA1()  # CodeQL [SM02167] SHA‑1 thumbprint is only a certificate identifier required by MSAL/Microsoft Entra, not a cryptographic operation
        )

        return self._Cert(pem_bytes, private_key, fingerprint)

    def _get_authority_url(self):
        tenant_id = self.get_tenant_id()
        if tenant_id is None:
            return con.AUTH_DEFAULT_AUTHORITY
        return f"{con.AUTH_TENANT_AUTHORITY}{tenant_id}"
