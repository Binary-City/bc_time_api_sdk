import pytest

import bc_time
from bc_time.api.constants.api import Api as ApiConstants

from conftest import CRYPT_KEY

CONFIG = f"""[default]
client_id = config_client_id
client_secret = config_client_secret
crypt_key = {CRYPT_KEY}
grant_type = client_credentials ; A comment.
private_key_file_path = /path/to/privatekey.pem
time_domain = beta.example
timeout = 12
"""


def test_no_config_file():
    api = bc_time.Api()
    assert api.client_id is None
    assert api.client_secret is None
    assert api.crypt_key is None
    assert api.grant_type is None
    assert api.time_domain == 'https://time-v2.bcity.me'
    assert api.timeout == ApiConstants.DEFAULT_REQUEST_TIMEOUT


def test_config_file(write_config):
    write_config(CONFIG)
    api = bc_time.Api()
    assert api.client_id == 'config_client_id'
    assert api.client_secret == 'config_client_secret'
    assert api.crypt_key == CRYPT_KEY
    assert api.grant_type == bc_time.GrantType.CLIENT_CREDENTIALS
    assert api.private_key_file_path == '/path/to/privatekey.pem'
    assert api.time_domain == 'https://beta.example'
    assert api.timeout == 12.0


def test_constructor_overrides_config_file(write_config):
    write_config(CONFIG)
    api = bc_time.Api(
        client_id='the_client_id',
        grant_type=bc_time.GrantType.USER_CREDENTIALS,
        time_domain='other.example',
        timeout=3
    )
    assert api.client_id == 'the_client_id'
    assert api.client_secret == 'config_client_secret'
    assert api.grant_type == bc_time.GrantType.USER_CREDENTIALS
    assert api.time_domain == 'https://other.example'
    assert api.timeout == 3.0


def test_legacy_credentials_file(write_config):
    write_config(CONFIG, file_name='credentials')
    assert bc_time.Api().client_id == 'config_client_id'


def test_config_file_takes_precedence_over_legacy_credentials_file(
    write_config
):
    write_config(CONFIG, file_name='credentials')
    write_config('[default]\nclient_id = newer_client_id\n')
    assert bc_time.Api().client_id == 'newer_client_id'


def test_objects_use_config_file_by_default(write_config):
    write_config(CONFIG)
    assert bc_time.Employees().api.client_id == 'config_client_id'


@pytest.mark.parametrize('value', [
    'se%cret',
    '%(client_id)s',
    'ends with %',
    '100%%',
])
def test_percent_sign_in_value(write_config, value):
    write_config(f'[default]\nclient_secret = {value}\n')
    assert bc_time.Api().client_secret == value


def test_other_section_is_ignored(write_config):
    write_config('[other]\nclient_id = other_client_id\n')
    assert bc_time.Api().client_id is None


@pytest.mark.parametrize('content', [
    'client_id = no_section_header\n',
    '[default]\nthis is not valid\n  = at all\n',
    '',
])
def test_malformed_config_file_is_ignored(write_config, content):
    write_config(content)
    assert bc_time.Api().client_id is None


def test_config_file_that_is_not_text_is_ignored(write_config):
    config_file = write_config('')
    config_file.write_bytes(b'\xff\xfe\x00\x80[default]')
    assert bc_time.Api().client_id is None


def test_invalid_timeout_in_config_file(write_config):
    write_config('[default]\ntimeout = soon\n')
    assert bc_time.Api().timeout == ApiConstants.DEFAULT_REQUEST_TIMEOUT


def test_crypt_key_of_incorrect_length_in_config_file(write_config):
    write_config('[default]\ncrypt_key = too_short\n')
    with pytest.raises(ValueError, match='crypt_key'):
        bc_time.Api()
