"""The provider profiles shared by the bridge and fresh-host installer."""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    key: str
    name: str
    credential_env: str
    catalog: str
    url: str
    context_window: int
    reasoning_effort: str | None = None
    routing_header: tuple[str, str] | None = None


DEFAULT_PROVIDER = 'mag'
PROVIDERS = {
    'mag': Provider('mag', 'AmSC MAG', 'AMSC_TOKEN', 'mag-models.json',
                    'https://mag.genesis.americansciencecloud.org/v1', 272000,
                    'high', ('X-AmSC-MAG-Provider', 'openai')),
    'alcf': Provider('alcf', 'ALCF Minerva', 'ALCF_TOKEN', 'alcf-models.json',
                     'https://inference-api.alcf.anl.gov/resource_server/minerva/api/v1',
                     1048576),
}
CREDENTIAL_ENVS = tuple(provider.credential_env for provider in PROVIDERS.values())


def provider_for(settings: Mapping[str, object]) -> Provider:
    key = settings.get('provider', DEFAULT_PROVIDER)
    if not isinstance(key, str) or key not in PROVIDERS:
        raise ValueError('Unsupported provider: choose mag or alcf')
    provider = PROVIDERS[key]
    if settings.get('credential_env', provider.credential_env) != provider.credential_env:
        raise ValueError(f'Provider {key} requires credential_env={provider.credential_env}')
    return provider
