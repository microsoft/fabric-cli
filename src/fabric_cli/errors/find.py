# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.


class FindErrors:
    @staticmethod
    def empty_filter_value(key: str) -> str:
        return f"Specify a nonempty value for '{key}'."

    @staticmethod
    def empty_list_element(key: str) -> str:
        return f"Empty element in list for '{key}'."

    @staticmethod
    def missing_query_or_filter() -> str:
        return "Specify a search query or at least one -P filter."

    @staticmethod
    def invalid_endorsement(value: str) -> str:
        return (
            f"'{value}' isn't a recognized endorsement. "
            "Expected Promoted, Certified, MasterData, or None."
        )

    @staticmethod
    def invalid_workspace_guid(value: str) -> str:
        return f"'{value}' isn't a valid workspace GUID."

    @staticmethod
    def invalid_label_guid(value: str) -> str:
        return f"'{value}' isn't a valid sensitivity label GUID."

    @staticmethod
    def too_many_filter_values(key: str, limit: int) -> str:
        return f"Too many values for '{key}'. Maximum is {limit}."

    @staticmethod
    def type_suggestion(message: str, suggestion: str) -> str:
        return f"{message} Did you mean '{suggestion}'?"

    @staticmethod
    def search_failed(message: str) -> str:
        return f"Catalog search failed: {message}"
