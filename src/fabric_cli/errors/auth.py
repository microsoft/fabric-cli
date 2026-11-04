# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.


from typing import Optional


class AuthErrors:
    @staticmethod
    def spn_auth_missing_tenant_id() -> str:
        return "Tenant ID is required for Service Principal authentication"

    @staticmethod
    def spn_auth_missing_client_id() -> str:
        return "Client ID is required for Service Principal authentication"

    @staticmethod
    def spn_auth_missing_client_secret() -> str:
        return (
            "Client secret is required for Service Principal authentication with secret"
        )

    @staticmethod
    def spn_auth_missing_cert_path() -> str:
        return "Certificate path is required for Service Principal authentication with certificate"

    @staticmethod
    def spn_auth_missing_federated_token() -> str:
        return "Federated token is required for Service Principal authentication with federated credential"

    @staticmethod
    def managed_identity_incompatible_vars() -> str:
        return "FAB_MANAGED_IDENTITY enabled is incompatible with FAB_SPN_CLIENT_SECRET, FAB_SPN_CERT_PATH, or FAB_SPN_FEDERATED_TOKEN"

    @staticmethod
    def spn_auth_missing_credential() -> str:
        return "Authentication credential is missing. Either FAB_SPN_CLIENT_SECRET, FAB_SPN_CERT_PATH or FAB_SPN_FEDERATED_TOKEN must be set"

    @staticmethod
    def encrypted_cache_error() -> str:
        return "An error occurred with the encrypted cache. Enable plaintext auth token fallback with 'config set encryption_fallback_enabled true'"

    @staticmethod
    def azure_token_required() -> str:
        return "Azure authentication token is required. You must set FAB_TOKEN_AZURE for operations against Azure APIs"

    @staticmethod
    def tenant_id_env_var_required() -> str:
        return "FAB_TENANT_ID must be set for SPN authentication"

    @staticmethod
    def public_key_not_found() -> str:
        return "Public key not found in JWKS"

    @staticmethod
    def invalid_scope(scope: str) -> str:
        return f"Invalid scope '{scope}'"

    @staticmethod
    def both_fab_and_onelake_tokens_required() -> str:
        return "Both FAB_TOKEN and FAB_TOKEN_ONELAKE are required"

    @staticmethod
    def env_var_token_identity_drift() -> str:
        return (
            "Identity mismatch detected in environment-variable tokens. "
            "The Fabric CLI session has been logged out. Ensure all tokens belong "
            "to the same identity and FAB_TENANT_ID matches their tenant, then "
            "rerun the command"
        )

    @staticmethod
    def invalid_env_var_token(variable: str) -> str:
        return (
            f"The access token provided through {variable} is invalid. "
            "Provide a valid token and try again"
        )

    @staticmethod
    def env_var_token_session_identity_drift() -> str:
        return (
            "Identity mismatch detected between environment-variable tokens and "
            "the authenticated session. The Fabric CLI session has been logged out. "
            "Rerun the command to continue with the environment-variable token identity"
        )

    @staticmethod
    def session_identity_recovery_failed() -> str:
        return (
            "Unable to verify the authenticated session identity. "
            "The Fabric CLI session has been logged out. Rerun the command"
        )

    @staticmethod
    def invalid_identity_type(identity_type: str, allowed_values: list) -> str:
        return f"The identity type '{identity_type}' is invalid. Allowed values are: {allowed_values}"

    @staticmethod
    def managed_identity_connection_failed() -> str:
        return "Failed to connect to the managed identity service"

    @staticmethod
    def managed_identity_token_failed() -> str:
        return "Failed to acquire token for managed identity"

    @staticmethod
    def access_token_error(error_description: Optional[str] = None) -> str:
        return (
            f"Failed to get access token: {error_description}"
            if error_description
            else "Failed to get access token"
        )

    @staticmethod
    def access_token_failed() -> str:
        return "Failed to obtain access token"

    @staticmethod
    def token_acquisition_failed() -> str:
        return AuthErrors.access_token_error(
            "Something went wrong while trying to acquire a token. Please try to "
            "run `fab auth logout` and then `fab auth login` to re-login and "
            "acquire new tokens"
        )

    @staticmethod
    def jwt_decode_failed() -> str:
        return "Failed to decode JWT token"

    @staticmethod
    def jwt_identity_claims_missing() -> str:
        return "The access token is invalid. Acquire a new token and try again"

    @staticmethod
    def invalid_cert_path(parameter_name: str) -> str:
        return f"The parameter '{parameter_name}' must be a valid path to a certificate file"

    @staticmethod
    def invalid_cert_format(parameter_name: str) -> str:
        return f"The parameter '{parameter_name}' must be a valid path to a PEM or PKCS12 certificate file"

    @staticmethod
    def invalid_jwt_token() -> str:
        return "Invalid JWT token"

    @staticmethod
    def invalid_cert_file_format() -> str:
        return "The certificate file format is invalid. It must be in PEM (.pem) or PKCS12 (.pfx or .p12) format"

    @staticmethod
    def cert_read_failed(error: str) -> str:
        return f"Failed to read certificate file: {error}"

    @staticmethod
    def only_supported_with_user_authentication() -> str:
        return "This operation is only supported with user authentication"

    @staticmethod
    def azure_cli_not_available() -> str:
        return (
            "Azure CLI is not installed or not logged in. "
            "Run 'az login' to authenticate, then retry"
        )

    @staticmethod
    def azure_cli_auth_failed(error_msg: str) -> str:
        return f"Azure CLI authentication failed: {error_msg}"

    @staticmethod
    def azure_cli_token_acquisition_failed() -> str:
        return (
            "Unable to get a token from Azure CLI. "
            "Run 'az login' to authenticate, then retry"
        )

    @staticmethod
    def azure_cli_identity_claims_missing() -> str:
        return "Azure CLI returned an invalid token. Run 'az login' to authenticate, then retry"

    @staticmethod
    def azure_cli_identity_changed() -> str:
        return (
            "Fabric CLI logged out due to change in Azure CLI identity. "
            "Run `fab auth login --azure-cli` to re-authenticate with the current Azure CLI identity"
        )

    @staticmethod
    def incompatible_authentication_arguments(arguments: list[str]) -> str:
        return f"Authentication arguments cannot be combined: {', '.join(arguments)}"

    @staticmethod
    def invalid_redirect_port() -> str:
        """Return the error for an out-of-range browser redirect port."""
        return "Value for --redirect-port must be between 1 and 65535"

    @staticmethod
    def redirect_port_unavailable(port: int) -> str:
        """Return the error for a browser redirect port that cannot be bound."""
        return (
            f"Redirect port {port} is unavailable. Free the port or choose another "
            "value for --redirect-port"
        )
