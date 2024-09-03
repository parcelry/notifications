"""Customer lookups in core-api."""
from parcelry_common.http import CoreClient


def build_client(config):
    return CoreClient(config.core_api_url, config.internal_api_token, timeout=5)
