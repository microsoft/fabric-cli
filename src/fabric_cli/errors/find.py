# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.


class FindErrors:
    @staticmethod
    def empty_filter_value(key: str) -> str:
        return f"Specify a nonempty value for '{key}'."

    @staticmethod
    def type_suggestion(message: str, suggestion: str) -> str:
        return f"{message} Did you mean '{suggestion}'?"

    @staticmethod
    def search_failed(message: str) -> str:
        return f"Catalog search failed: {message}"
