import json
import threading
import time
from base64 import b64decode
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from bc_time import GrantType, RequestStatus
from bc_time.api.constants.api import Api as ApiConstants
from bc_time.oauth2.token import Token
from bc_time.system.constants.datetime.format import Format as DateTimeFormat
from bc_time.system.encryption.crypt import Crypt

from conftest import CRYPT_KEY, FakeResponse, FakeSession

TOKEN_URL = 'https://time.example/oauth2/token/'


def make_token(session: FakeSession = None, **kwargs) -> Token:
    token_kwargs = {
        'client_id': 'the_client_id',
        'client_secret': 'the_client_secret',
        'grant_type': GrantType.CLIENT_CREDENTIALS,
        'oauth2_token_url': TOKEN_URL,
    }
    token_kwargs.update(kwargs)
    token = Token(**token_kwargs)
    if session is None:
        session = FakeSession(crypt_key=token_kwargs.get('crypt_key'))
    token.session = session
    return token


def expire_in(token: Token, seconds: int) -> None:
    expire = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    token.token_expire_as_str = expire.strftime(
        DateTimeFormat.MY_SQL_DATE_TIME
    )


def test_client_credentials():
    token = make_token()
    token_acquired, response_data = token.request_token()
    assert token_acquired is True
    assert response_data['access_token'] == 'token_1'
    assert token.token == 'token_1'
    assert token.session.token_requests == [{
        'url': TOKEN_URL,
        'data': {
            'grant_type': 'client_credentials',
            'client_id': 'the_client_id',
            'client_secret': 'the_client_secret',
        },
        'timeout': ApiConstants.DEFAULT_REQUEST_TIMEOUT,
    }]


def test_expire_is_stored_in_utc():
    token = make_token(session=FakeSession(expires_in=3600))
    token.request_token()
    expire = datetime.strptime(
        token.token_expire_as_str,
        DateTimeFormat.MY_SQL_DATE_TIME
    ).replace(tzinfo=timezone.utc)
    seconds_until_expire = (
        expire - datetime.now(timezone.utc)
    ).total_seconds()
    assert 3590 < seconds_until_expire <= 3600


def test_client_secret_is_encrypted_if_crypt_key_is_given():
    token = make_token(crypt_key=CRYPT_KEY)
    token_acquired, _ = token.request_token()
    assert token_acquired is True
    sent_secret = token.session.token_requests[0]['data']['client_secret']
    assert sent_secret != 'the_client_secret'
    assert Crypt(key=CRYPT_KEY).decrypt(sent_secret) == 'the_client_secret'


def test_authorisation_code():
    token = make_token(grant_type=GrantType.AUTH_CODE, code='the_code')
    token_acquired, _ = token.request_token()
    assert token_acquired is True
    assert token.session.token_requests[0]['data'] == {
        'grant_type': 'authorisation_code',
        'client_id': 'the_client_id',
        'client_secret': 'the_client_secret',
        'code': 'the_code',
    }


def test_user_credentials_are_sent_and_then_discarded():
    token = make_token(
        grant_type=GrantType.USER_CREDENTIALS,
        crypt_key=CRYPT_KEY
    )
    token.username = 'the_username'
    token.password = 'the_password'
    token_acquired, _ = token.request_token()
    assert token_acquired is True
    sent_data = token.session.token_requests[0]['data']
    assert sent_data['username'] == 'the_username'
    crypt = Crypt(key=CRYPT_KEY)
    assert crypt.decrypt(sent_data['password']) == 'the_password'
    assert token.username is None
    assert token.password is None


def test_user_credentials_are_discarded_if_the_request_fails(
    connection_error
):
    token = make_token(grant_type=GrantType.USER_CREDENTIALS)
    token.username = 'the_username'
    token.password = 'the_password'
    token.session.token_responses.append(connection_error)
    token_acquired, _ = token.request_token()
    assert token_acquired is False
    assert token.username is None
    assert token.password is None


def test_jwt_bearer(tmp_path):
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048
    )
    private_key_file = tmp_path / 'privatekey.pem'
    private_key_file.write_bytes(private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption()
    ))
    token = make_token(
        client_secret=None,
        grant_type=GrantType.JWT_BEARER,
        private_key_file_path=str(private_key_file)
    )
    token_acquired, _ = token.request_token()
    assert token_acquired is True
    sent_data = token.session.token_requests[0]['data']
    assert sent_data['grant_type'] == GrantType.JWT_BEARER
    header, claims, signature = sent_data['assertion'].split('.')
    assert json.loads(b64decode(header)) == {'algo': 1}
    claims_data = json.loads(b64decode(claims))
    assert claims_data['client_id'] == 'the_client_id'
    assert claims_data['issued'] < claims_data['expire']
    # Raises an InvalidSignature if the signature is not valid.
    private_key.public_key().verify(
        b64decode(signature),
        f'{header}.{claims}'.encode(),
        padding.PKCS1v15(),
        hashes.SHA1()
    )


@pytest.mark.parametrize('content', [None, b'this is not a private key'])
def test_jwt_bearer_with_unusable_private_key_file(tmp_path, content):
    private_key_file = tmp_path / 'privatekey.pem'
    if content is not None:
        private_key_file.write_bytes(content)
    token = make_token(
        grant_type=GrantType.JWT_BEARER,
        private_key_file_path=str(private_key_file)
    )
    token_acquired, response_data = token.request_token()
    assert token_acquired is False
    assert response_data['status'] == RequestStatus.data_invalid
    assert 'error_description' in response_data
    assert token.session.token_requests == []


@pytest.mark.parametrize('kwargs', [
    {'client_id': None},
    {'client_secret': None},
    {'oauth2_token_url': None},
    {'grant_type': None},
    {'grant_type': 'no_such_grant_type'},
    {'grant_type': GrantType.IMPLICIT},
    {'grant_type': GrantType.AUTH_CODE},  # No code.
    {'grant_type': GrantType.JWT_BEARER},  # No private key file path.
    {'grant_type': GrantType.USER_CREDENTIALS},  # No username or password.
])
def test_missing_or_invalid_credentials(kwargs):
    token = make_token(**kwargs)
    token_acquired, response_data = token.request_token()
    assert token_acquired is False
    assert response_data['status'] == RequestStatus.data_invalid
    assert 'error_description' in response_data
    assert token.session.token_requests == []
    assert token.token is None


def test_valid_token_is_reused():
    token = make_token()
    assert token.request_token()[0] is True
    assert token.request_token() == (True, None)
    assert len(token.session.token_requests) == 1


def test_expired_token_is_renewed():
    token = make_token()
    token.request_token()
    expire_in(token, seconds=-1)
    token_acquired, _ = token.request_token()
    assert token_acquired is True
    assert token.token == 'token_2'


def test_token_is_renewed_shortly_before_it_expires():
    token = make_token()
    token.request_token()
    expire_in(token, seconds=ApiConstants.TOKEN_EXPIRE_MARGIN + 60)
    token.request_token()
    assert len(token.session.token_requests) == 1
    expire_in(token, seconds=ApiConstants.TOKEN_EXPIRE_MARGIN - 5)
    token.request_token()
    assert len(token.session.token_requests) == 2


def test_invalidate():
    token = make_token()
    token.request_token()
    token.invalidate()
    assert token.token is None
    assert token.token_expire_as_str is None
    token.request_token()
    assert token.token == 'token_2'


def test_no_response(connection_error):
    token = make_token()
    token.session.token_responses.append(connection_error)
    token_acquired, response_data = token.request_token()
    assert token_acquired is False
    assert response_data['status'] == RequestStatus.no_response
    assert 'unreachable' in response_data['error_description']


def test_http_status_other_than_ok():
    token = make_token()
    token.session.token_responses.append(FakeResponse('Oops', 500))
    token_acquired, response_data = token.request_token()
    assert token_acquired is False
    assert response_data['status'] == RequestStatus.response_invalid
    assert '500' in response_data['error_description']


@pytest.mark.parametrize('text', ['', '<html>Maintenance</html>', '[1, 2]'])
def test_response_that_is_not_a_json_object(text):
    token = make_token()
    token.session.token_responses.append(FakeResponse(text))
    token_acquired, response_data = token.request_token()
    assert token_acquired is False
    assert response_data['status'] == RequestStatus.response_json_invalid


def test_rejection_by_the_api_is_passed_on():
    token = make_token()
    token.session.token_responses.append(
        {'status': RequestStatus.client_secret_invalid}
    )
    token_acquired, response_data = token.request_token()
    assert token_acquired is False
    assert response_data == {'status': RequestStatus.client_secret_invalid}
    assert token.token is None


def test_rejection_without_a_status_is_given_a_status():
    token = make_token()
    token.session.token_responses.append({'error': 'invalid_client'})
    token_acquired, response_data = token.request_token()
    assert token_acquired is False
    assert response_data['status'] == RequestStatus.response_invalid
    assert response_data['error'] == 'invalid_client'
    assert 'error_description' in response_data


@pytest.mark.parametrize('expires_in', ['soon', None, [3600]])
def test_invalid_expires_in(expires_in):
    token = make_token(session=FakeSession(expires_in=expires_in))
    token_acquired, response_data = token.request_token()
    assert token_acquired is False
    assert response_data['status'] == RequestStatus.response_json_invalid
    assert token.token is None


def test_expires_in_as_str():
    token = make_token(session=FakeSession(expires_in='3600'))
    assert token.request_token()[0] is True
    assert token.request_token() == (True, None)


def test_encrypted_response():
    token = make_token(crypt_key=CRYPT_KEY)
    token_acquired, response_data = token.request_token()
    assert token_acquired is True
    assert response_data['access_token'] == 'token_1'


def test_plain_response_is_accepted_if_crypt_key_is_given():
    token = make_token(crypt_key=CRYPT_KEY, session=FakeSession())
    token_acquired, _ = token.request_token()
    assert token_acquired is True


def test_crypt_key_of_incorrect_length_raises_value_error():
    token = make_token(crypt_key='too short', session=FakeSession())
    with pytest.raises(ValueError, match='crypt_key'):
        token.request_token()
    assert token.session.token_requests == []


@pytest.mark.parametrize('timeout, expected', [
    (5, 5.0),
    ('2.5', 2.5),
    (0, ApiConstants.DEFAULT_REQUEST_TIMEOUT),
    (-1, ApiConstants.DEFAULT_REQUEST_TIMEOUT),
    ('abc', ApiConstants.DEFAULT_REQUEST_TIMEOUT),
    (True, ApiConstants.DEFAULT_REQUEST_TIMEOUT),
    (float('inf'), ApiConstants.DEFAULT_REQUEST_TIMEOUT),
    (float('nan'), ApiConstants.DEFAULT_REQUEST_TIMEOUT),
    (None, ApiConstants.DEFAULT_REQUEST_TIMEOUT),
])
def test_timeout(timeout, expected):
    token = make_token(timeout=timeout)
    token.request_token()
    assert token.session.token_requests[0]['timeout'] == expected


def test_threads_do_not_request_a_token_at_the_same_time():
    class SlowSession(FakeSession):
        def post(self, url, data=None, timeout=None):
            time.sleep(0.05)
            return super().post(url, data=data, timeout=timeout)

    token = make_token(session=SlowSession())
    results = []
    threads = [
        threading.Thread(
            target=lambda: results.append(token.request_token()[0])
        )
        for _ in range(8)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [True] * 8
    assert len(token.session.token_requests) == 1
