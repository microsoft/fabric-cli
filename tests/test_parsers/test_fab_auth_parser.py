# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

"""Tests for authentication argument parsing."""

import pytest

from fabric_cli.core.fab_parser_setup import CustomArgumentParser
from fabric_cli.parsers import fab_auth_parser


def _build_auth_parser() -> CustomArgumentParser:
    """Build a parser with auth subcommands registered."""
    parser = CustomArgumentParser()
    subparsers = parser.add_subparsers(dest="command")
    fab_auth_parser.register_parser(subparsers)
    return parser


class TestAuthParserAzureCli:
    """Verify --azure-cli flag is parsed correctly."""

    def test_azure_cli_flag_sets_attribute_success(self) -> None:
        """--azure-cli should map to args.azure_cli=True."""
        parser = _build_auth_parser()
        args = parser.parse_args(["auth", "login", "--azure-cli"])
        assert args.azure_cli is True

    def test_azure_cli_flag_absent_defaults_false_success(self) -> None:
        """Without --azure-cli, azure_cli should be falsy."""
        parser = _build_auth_parser()
        args = parser.parse_args(["auth", "login"])
        assert args.azure_cli is False


class TestAuthParserRedirectPort:
    """Verify --redirect-port is parsed correctly."""

    def test_redirect_port_sets_integer_success(self) -> None:
        """--redirect-port should map to an integer value."""
        parser = _build_auth_parser()
        args = parser.parse_args(["auth", "login", "--redirect-port", "8400"])
        assert args.redirect_port == 8400

    def test_redirect_port_absent_defaults_none_success(self) -> None:
        """Without --redirect-port, the value should be None."""
        parser = _build_auth_parser()
        args = parser.parse_args(["auth", "login"])
        assert args.redirect_port is None

    @pytest.mark.parametrize(
        "arguments",
        [
            ["auth", "login", "--redirect-port", "not-a-port"],
            ["auth", "login", "--redirect-port"],
        ],
    )
    def test_redirect_port_rejects_invalid_integer_failure(
        self, arguments: list[str]
    ) -> None:
        """--redirect-port should require an integer value."""
        parser = _build_auth_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(arguments)
