# `start` Command

Start a resource.

**Supported Types:**

- `.Capacity`
- `.MirroredDatabase`
- `.Monitoring`

**Usage:**

```
fab start <path> [-f]
```

**Parameters:**

- `<path>`: Path to the resource.
- `-f, --force`: Force start without confirmation. Optional.

**Example:**

```
fab start ws1.Workspace/monitor.Monitoring
```

For Monitoring, `start` enables data collection using the existing definition.
Configure a destination with `import` before starting collection. Starting the same
item again succeeds. If another Monitoring item is already collecting in the
workspace, the service returns `409 Conflict`; the existing collector is unchanged.

Requires both the workspace Admin role and write permission on the Monitoring item.
Check the state with `fab get <path> -q properties.dataCollectionState`.
