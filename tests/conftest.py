"""Shared pytest fixtures for the TBC integration test suite."""
import pytest

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Make custom_components/ discoverable, as required by pytest-homeassistant-custom-component."""
    yield
