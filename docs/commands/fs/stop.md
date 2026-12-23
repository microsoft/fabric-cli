# `stop` Command

Stop a resource.

**Supported Types:**

- `.Capacity`
- `.MirroredDatabase`
- `.Monitoring`

**Usage:**

```
fab stop <path> [-f]
```

**Parameters:**

- `<path>`: Path to the resource.
- `-f, --force`: Force stop without confirmation. Optional.

**Example:**

```
fab stop ws1.Workspace/monitor.Monitoring
```

For Monitoring, `stop` disables data collection without changing the definition.
Stopping an already-disabled item succeeds. The usual confirmation prompt applies
unless `-f` is supplied.

Requires both the workspace Admin role and write permission on the Monitoring item.
Check the state with `fab get <path> -q properties.dataCollectionState`.

