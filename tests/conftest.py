import json
from pathlib import Path

import pytest
from requests.exceptions import ConnectionError as RequestsConnectionError

import bc_time
from bc_time.system.encryption.crypt import Crypt

CRYPT_KEY = 'k' * Crypt.KEY_LENGTH


class FakeResponse:
    def __init__(self, text: str, status_code: int = 200) -> None:
        self.text = text
        self.status_code = status_code


class FakeSession:
    """Stands in for requests.Session; nothing is sent over the network.

    Responses are served in the order that they were queued. A response may
    be a dict (served as JSON, encrypted if a crypt key is given), a
    FakeResponse (served as is) or an exception (raised). A token is issued
    for a token request if no token response is queued.
    """

    def __init__(self, crypt_key: str = None, expires_in=3600) -> None:
        self.crypt_key = crypt_key
        self.expires_in = expires_in
        self.token_responses = []
        self.api_responses = []
        self.token_requests = []
        self.api_requests = []
        self.closed = False

    def post(self, url, data=None, timeout=None) -> FakeResponse:
        self.token_requests.append(
            {'url': url, 'data': data, 'timeout': timeout}
        )
        if self.token_responses:
            return self.__serve(self.token_responses.pop(0))
        return self.__serve({
            'access_token': f'token_{len(self.token_requests)}',
            'expires_in': self.expires_in,
        })

    def request(self, method, url, timeout=None, **kwargs) -> FakeResponse:
        self.api_requests.append(
            {'method': method, 'url': url, 'timeout': timeout, **kwargs}
        )
        return self.__serve(self.api_responses.pop(0))

    def close(self) -> None:
        self.closed = True

    def sent_data(self, index: int = -1) -> dict:
        """Return the data of an API request, decrypted where applicable."""
        api_request = self.api_requests[index]
        sent = api_request.get('params') or api_request.get('data')
        if self.crypt_key is None:
            return sent
        decrypted_data = Crypt(key=self.crypt_key).decrypt(sent['data'])
        return {
            'access_token': sent['access_token'],
            **json.loads(decrypted_data),
        }

    def __serve(self, response) -> FakeResponse:
        if isinstance(response, Exception):
            raise response
        if isinstance(response, FakeResponse):
            return response
        text = json.dumps(response)
        if self.crypt_key is not None:
            text = Crypt(key=self.crypt_key).encrypt(text)
        return FakeResponse(text)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch) -> Path:
    """Keep the config file of the developer out of the tests."""
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    return tmp_path


@pytest.fixture
def write_config(home):
    def _write_config(content: str, file_name: str = 'config') -> Path:
        config_directory = home / '.bc_time'
        config_directory.mkdir(exist_ok=True)
        config_file = config_directory / file_name
        config_file.write_text(content, encoding='utf-8')
        return config_file
    return _write_config


@pytest.fixture
def make_api():
    def _make_api(session: FakeSession = None, **kwargs) -> bc_time.Api:
        api_kwargs = {
            'client_id': 'the_client_id',
            'client_secret': 'the_client_secret',
            'grant_type': bc_time.GrantType.CLIENT_CREDENTIALS,
        }
        api_kwargs.update(kwargs)
        if session is None:
            session = FakeSession(crypt_key=api_kwargs.get('crypt_key'))
        api = bc_time.Api(**api_kwargs)
        api.session = session
        api.token.session = session
        return api
    return _make_api


@pytest.fixture
def connection_error() -> RequestsConnectionError:
    return RequestsConnectionError('The network is unreachable.')
