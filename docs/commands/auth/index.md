# Authentication Commands

The `auth` commands manage how you authenticate with the Fabric CLI. The CLI supports multiple authentication methods for both interactive and automated scenarios.

**Supported Types:**

Not resource-specific; applies to CLI authentication context.

## Available Commands

| Command | Description | Usage |
| --- | --- | --- |
| `auth login` | Log in to Fabric CLI | `auth login [parameters]` |
| `auth logout` | Log out of current session | `auth logout` |
| `auth status` | Show authentication status | `auth status` |

---

### login

Authenticate with Fabric CLI.

**Usage:**

#### Interactive login

Uses the default tenant unless `--tenant` is specified.

```
fab auth login [--tenant <tenant_id>] [--redirect-port <port>]
```

Use `--redirect-port` to skip authentication-method selection and choose a fixed local callback port when interactive browser authentication is required. This is useful when signing in on a remote machine through SSH port forwarding. The value must be between 1 and 65535. If MSAL needs interactive authentication and cannot bind the port, login fails with an actionable error. Cached tokens may satisfy login without opening a browser or binding the port; this option does not force reauthentication. Specifying it disables platform authentication brokers for the login attempt.

#### Azure CLI

`--tenant` cannot be used with `--azure-cli`. Uses the tenant from the existing `az login` session. 

```
fab auth login --azure-cli
```

#### Service principal
```
# Service principal with secret
fab auth login -u <client_id> -p <client_secret> --tenant <tenant_id>

# Service principal with certificate
fab auth login -u <client_id> --certificate <path> --tenant <tenant_id>
```

#### Workload identity
```
fab auth login -u <client_id> --federated-token <token> --tenant <tenant_id>
```

**Parameters:**

- `-u, --user`: Client ID for service principal. Optional.
- `-p, --password`: Client secret for service principal. Optional.
- `--federated-token`: Federated token for workload identity. Optional.
- `--certificate`: Path to certificate file. Optional.
- `--azure-cli`: Use an existing Azure CLI login session as the token provider. Requires Azure CLI to be installed and logged in (`az login`). Optional.
- `--tenant`: Tenant ID. Optional.
- `--redirect-port`: Port for the local callback server used by interactive browser authentication. Optional. Cannot be combined with non-user authentication options.

---

### logout

End the current authentication session.

**Usage:**

```
fab auth logout
```

---

### status

Display current authentication state.

**Usage:**

```
fab auth status
```

---

For more examples and detailed scenarios, see [Authentication Examples](../../examples/auth_examples.md).
