# `find` Command

Search the OneLake catalog for workspaces, workspace apps, items, and objects inside items. For example, you can find a table by column name without knowing its parent item.

**Usage:**

```
fab find [query] [-P <params>]... [--highlight] [-l] [-q <jmespath>] [--json]
```

**Parameters:**

- `[query]`: Optional search text (required unless `-P` is supplied). Searches display names and descriptions. Items and workspace apps also match the workspace name. Tables also match their path and column names and descriptions. A column match returns the containing table. Wrap a phrase in double quotes to match it exactly. Omit `[query]` with `-P` to run a filter-only search.
- `-P, --params`: Filter results on the server. Repeat `-P` or separate filters with commas. Results must satisfy every filter, even if you repeat a key. Use `type=[Report,Notebook]` to match either type or `type!=[Report,Notebook]` to exclude both. Empty assignments, empty list elements, unrecognized endorsement values, invalid label GUIDs, and over-limit value counts are rejected before the CLI sends a request.
- `--highlight`: Request matched text snippets (`@search.highlights`) on the initial search request and display them under `highlights`.
- `-l, --long`: Show one block of key-value pairs per result, including full names, IDs, descriptions, parent item and immediate parent object fields, governance metadata, and `@search.score` when present. Text output omits empty fields and uses the same layout on screen, in a pipe, or in a file.
- `-q, --query`: Apply a JMESPath expression to the results. Filtering whole results keeps the selected layout. If you select fields or compute a value, the query controls the layout. Use `-l` to make detailed fields available to the query.
- `--json`: Return an array in `result.data`. A single object or scalar becomes a one-element array. No matches or a null query result produce `[]`.

**Supported filter parameters:**

| Parameter   | Description |
|-------------|-------------|
| `type` | Entry type, such as `Report`, `Table`, `Workspace`, or `WorkspaceApp`. |
| `parent_item_type` | Type of the parent item for entries that have one, such as tables in a lakehouse. For example, `type=Table,parent_item_type=Lakehouse` finds tables in lakehouses. Both `=` and `!=` return only entries that have a parent item. |
| `workspace` | Containing workspace ID or full display name. The CLI treats GUIDs as IDs. Names are case-insensitive and can match multiple workspaces. |
| `endorsement` | `Promoted`, `Certified`, `MasterData`, or `None` for entries without an endorsement. |
| `label` | Sensitivity label ID (GUID). |

Workspace name filtering depends on the [Catalog Search API](https://learn.microsoft.com/en-us/rest/api/fabric/core/catalog/search) rollout. If your environment doesn't support it or the name isn't unique, use the workspace ID. To find the ID, search with `-P type=Workspace -l` and check the full name. An exact phrase can also match a longer name.

The Catalog Search API matches `type` and `parent_item_type` values case-insensitively. For example, `-P type=table` and `-P type=Table` are equivalent. JMESPath comparisons with `-q` are case-sensitive, so use the type as it appears in the results.

Press Tab after `-P ` to see filter keys, or after `type=Lake` to complete a type name. In command-line mode, [enable Tab completion](../essentials/autocompletion.md) first. Suggestions work offline and don't restrict which types you can search for. If the API returns `TypeNotFound`, the CLI suggests a close match when it finds one.

**Examples:**

```
# search for items by name or description
fab find 'sales report'

# search for lakehouses only
fab find 'data' -P type=Lakehouse

# find lakehouse tables by table or column name
fab find 'customer_id' -P type=Table,parent_item_type=Lakehouse

# search within a workspace by ID
fab find 'sales' -P workspace=7f2c8a91-3b4d-4e5f-a6b7-c8d9e0f1a2b3

# find a workspace and its ID
fab find '"Finance"' -P type=Workspace -l

# search for multiple item types (bracket syntax)
fab find 'dashboard' -P type=[Report,SemanticModel]

# exclude a type
fab find 'data' -P type!=Dashboard

# find certified or promoted items
fab find 'sales' -P endorsement=[Certified,Promoted]

# find workspace apps with a specific sensitivity label
fab find 'sales' -P type=WorkspaceApp,label=44444444-4444-4444-4444-444444444444 -l

# require both filters, just like -P type=Table,workspace=Finance
fab find sales -P workspace=Finance -P type=Table

# filter-only search without search text
fab find -P type=Workspace

# include matched text snippets
fab find 'revenue' --highlight

# count matches, including zero
fab find sales --json -q "length(@)"

# select the first result
fab find sales --json -q "[0]"

# show only the selected columns, using a detailed field
fab find sales -l -q "[].{title:name, trust:endorsement}"

# select the IDs needed to work with each table's parent item in a script
fab find 'sales' -P type=Table --json -q "[].{name: name, parent_item_id: parent_item_id, workspace_id: workspace_id}"
```

**Behavior:**

- Results include only entries you have access to.
- The default text table shows names, types, workspaces (omitted when no result has a containing workspace, such as uniform workspace searches), and descriptions when available. For entries that have a parent item, such as tables in a lakehouse, `type` identifies the entry type and `parent_item_type` and `parent_item_name` identify the parent item.
- Use `-l` to see IDs in text output. Each result has its own `id` and, when applicable, a containing `workspace_id` (omitted when no result has one). For an entry with a parent item, use `parent_item_id` with `workspace_id` to act on the parent item.
- In scripts, use `--json` and read fields by name from `result.data` instead of parsing text columns. JSON includes IDs without `-l` and omits `workspace` and `workspace_id` unless at least one result in the set has a containing workspace. To get a fixed set of fields, select them with `-q`.
- With `-l`, an object nested inside another object includes `parent_object_type`, `parent_object_name`, and `parent_object_id`. For example, a table in the `dbo` schema has `parent_object_type` set to `Schema` and `parent_object_name` set to `dbo`. If the parent item is the direct parent, the CLI omits these fields.
- With `-l`, items, workspace apps, and objects can include `endorsement`, `sensitivity_label` (formatted as `<Parent> > <Child>` for sublabels), and `sensitivity_label_id` when set on that entry, plus `score` (`@search.score`). Items published through an app can also include `workspace_app` and `workspace_app_id`. Workspaces never have endorsement or sensitivity labels, and objects don't inherit those fields from their parent item.
- New workspaces and items can take a few minutes to appear. Tables can take hours, and coverage varies by item type. If you can't find a table, check its parent item's metadata.
- In the interactive `fab` shell, `find` requests 30 results per page, displays `Showing <n> out of ~<approx> results` when more pages exist and `@search.approxCount` is returned (or `Showing <n> results (more available)` otherwise), and applies `-q` to each page. A count such as `length(@)` counts that page only.
- In command-line mode (`fab find ...`), the CLI fetches all pages before applying `-q` once. If the search returns no entries, `-q "length(@)" --json` returns `[0]` in `result.data`.