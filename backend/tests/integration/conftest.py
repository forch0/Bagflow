"""Shared integration fixtures: case_env + client are defined in
test_cases.py and re-exported here so every integration module can use
them without import-time fixture redefinition warnings."""

from tests.integration.test_cases import case_env, client  # noqa: F401
