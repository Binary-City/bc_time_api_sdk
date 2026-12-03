from datetime import datetime, timezone

import pytest

import bc_time
from bc_time import GrantType, RequestStatus
from bc_time.api.constants.api import Api as ApiConstants
from bc_time.api.enumerators.content_type import ContentType

from conftest import CRYPT_KEY, FakeResponse, FakeSession

SUCCESS = {'status': RequestStatus.success, 'data': [{'uid': 1}]}


@pytest.fixture(params=[None, CRYPT_KEY], ids=['plain', 'encrypted'])
def api(request, make_api) -> bc_time.Api:
    """An API object, both without and with encryption."""
    return make_api(crypt_key=request.param)


# Construction.

@pytest.mark.parametrize('time_domain, expected', [
    (None, 'https://time-v2.bcity.me'),
    ('beta.example', 'https://beta.example'),
    ('beta.example/', 'https://beta.example'),
    ('https://beta.example//', 'https://beta.example'),
    ('http://localhost:8080', 'http://localhost:8080'),
])
def test_time_domain(make_api, time_domain, expected):
    api = make_api(time_domain=time_domain)
    assert api.time_domain == expected
    assert api.api_url == f'{expected}/api/'
    assert api.oauth2_token_url == f'{expected}/oauth2/token/'
    assert api.oauth2_authorise_url == f'{expected}/oauth2/authorise/'


def test_requests_are_sent_to_the_time_domain(make_api):
    api = make_api(time_domain='beta.example')
    api.session.api_responses.append(SUCCESS)
    api.get_one(ContentType.employee, content_uid=1)
    session = api.session
    assert session.token_requests[0]['url'] == (
        'https://beta.example/oauth2/token/'
    )
    assert session.api_requests[0]['url'] == 'https://beta.example/api/'


@pytest.mark.parametrize('timeout, expected', [
    (None, ApiConstants.DEFAULT_REQUEST_TIMEOUT),
    (5, 5.0),
    ('7.5', 7.5),
    (0, ApiConstants.DEFAULT_REQUEST_TIMEOUT),
    (-3, ApiConstants.DEFAULT_REQUEST_TIMEOUT),
    ('abc', ApiConstants.DEFAULT_REQUEST_TIMEOUT),
])
def test_timeout(make_api, timeout, expected):
    api = make_api(timeout=timeout)
    api.session.api_responses.append(SUCCESS)
    api.get_one(ContentType.employee, content_uid=1)
    assert api.timeout == expected
    assert api.session.token_requests[0]['timeout'] == expected
    assert api.session.api_requests[0]['timeout'] == expected


@pytest.mark.parametrize('crypt_key', ['', 'too short', 'k' * 16, 'k' * 33])
def test_crypt_key_of_incorrect_length_raises_value_error(crypt_key):
    with pytest.raises(ValueError, match='crypt_key'):
        bc_time.Api(crypt_key=crypt_key)


def test_crypt_key_that_is_not_a_str_raises_type_error():
    with pytest.raises(TypeError, match='crypt_key'):
        bc_time.Api(crypt_key=b'k' * 32)


def test_token_inherits_from_api(make_api):
    api = make_api(crypt_key=CRYPT_KEY, timeout=5, code='the_code')
    token = api.token
    assert token.client_id == 'the_client_id'
    assert token.client_secret == 'the_client_secret'
    assert token.crypt_key == CRYPT_KEY
    assert token.grant_type == GrantType.CLIENT_CREDENTIALS
    assert token.code == 'the_code'
    assert token.timeout == 5.0
    assert token.crypt is api.crypt
    assert token.session is api.session


# Reading.

def test_get_one(api):
    api.session.api_responses.append(SUCCESS)
    response_data = api.get_one(ContentType.employee, content_uid=7)
    assert response_data == SUCCESS
    assert api.session.api_requests[0]['method'] == 'get'
    assert api.session.sent_data() == {
        'access_token': 'token_1',
        'content_type_id': 22,
        'content_uid': 7,
    }


def test_get_one_without_content_uid(api):
    api.session.api_responses.append(SUCCESS)
    api.get_one(ContentType.api_authorisation, content_uid=None)
    assert api.session.sent_data()['content_uid'] is None


def test_get_many(api):
    api.session.api_responses.append(SUCCESS)
    response_data = api.get_many(ContentType.employee, content_uids=[1, 2, 3])
    assert response_data == SUCCESS
    assert api.session.sent_data() == {
        'access_token': 'token_1',
        'content_type_id': 22,
        'content_uid': '1,2,3',
    }


@pytest.mark.parametrize('content_uids', [[], None, ()])
def test_get_many_without_content_uids(api, content_uids):
    response_data = api.get_many(ContentType.employee, content_uids)
    assert response_data['status'] == RequestStatus.uid_invalid
    assert api.session.token_requests == []
    assert api.session.api_requests == []


def test_get_all_using_pagination(api):
    api.session.api_responses.append(SUCCESS)
    response_data = api.get_all_using_pagination(
        ContentType.employee,
        filters={'filter_status': bc_time.Status.active},
        page=3,
        row_count=25
    )
    assert response_data == SUCCESS
    assert api.session.sent_data() == {
        'access_token': 'token_1',
        'content_type_id': 22,
        'content_uid': ApiConstants.UID_GET_ALL,
        'page': 3,
        'row_count': 25,
        'filter_status': 1,
    }


def test_get_all_using_pagination_defaults(api):
    api.session.api_responses.append(SUCCESS)
    api.get_all_using_pagination(ContentType.employee)
    sent_data = api.session.sent_data()
    assert sent_data['page'] == 1
    assert sent_data['row_count'] == ApiConstants.MAX_ROW_COUNT


@pytest.mark.parametrize('row_count', [101, 500, '500'])
def test_row_count_is_limited_to_the_maximum(api, row_count):
    api.session.api_responses.append(SUCCESS)
    api.get_all_using_pagination(
        ContentType.employee,
        page=3,
        row_count=row_count
    )
    sent_data = api.session.sent_data()
    assert sent_data['page'] == 3
    assert sent_data['row_count'] == ApiConstants.MAX_ROW_COUNT


@pytest.mark.parametrize('page, row_count', [
    (0, 50),
    (-1, 50),
    (None, 50),
    ('abc', 50),
    (1, 0),
    (1, -5),
    (1, None),
    (1, 'abc'),
])
def test_invalid_pagination_is_not_sent(api, page, row_count):
    api.session.api_responses.append(SUCCESS)
    api.get_all_using_pagination(
        ContentType.employee,
        page=page,
        row_count=row_count
    )
    sent_data = api.session.sent_data()
    assert 'page' not in sent_data
    assert 'row_count' not in sent_data


# Writing.

def test_create(api):
    api.session.api_responses.append(SUCCESS)
    response_data = api.create(ContentType.visitor, payload={'name': 'Jo'})
    assert response_data == SUCCESS
    assert api.session.api_requests[0]['method'] == 'post'
    assert api.session.sent_data() == {
        'access_token': 'token_1',
        'content_type_id': 95,
        'name': 'Jo',
    }


def test_update(api):
    api.session.api_responses.append(SUCCESS)
    api.update(ContentType.visitor, content_uid=9, payload={'name': 'Jo'})
    assert api.session.api_requests[0]['method'] == 'post'
    assert api.session.sent_data() == {
        'access_token': 'token_1',
        'content_type_id': 95,
        'content_uid': 9,
        'name': 'Jo',
    }


def test_create_many(make_api):
    api = make_api(crypt_key=CRYPT_KEY)
    api.session.api_responses.append(SUCCESS)
    payloads = [{'name': 'Jo'}, {'name': 'Al'}]
    api.create(
        ContentType.visitor,
        payload=payloads,
        content_uid=ApiConstants.UID_POST_MANY
    )
    assert api.session.sent_data() == {
        'access_token': 'token_1',
        'content_type_id': 95,
        'content_uid': ApiConstants.UID_POST_MANY,
        'data': payloads,
    }


def test_payload_that_can_not_be_serialised(make_api):
    api = make_api(crypt_key=CRYPT_KEY)
    response_data = api.update(
        ContentType.visitor,
        content_uid=9,
        payload={'when': datetime.now(timezone.utc)}
    )
    assert response_data['status'] == RequestStatus.data_invalid
    assert 'JSON' in response_data['error_description']
    assert api.session.api_requests == []


def test_filter_that_can_not_be_serialised(make_api):
    api = make_api(crypt_key=CRYPT_KEY)
    response_data = api.get_all_using_pagination(
        ContentType.visitor,
        filters={'filter_when': datetime.now(timezone.utc)}
    )
    assert response_data['status'] == RequestStatus.data_invalid
    assert api.session.api_requests == []


# Failures.

def test_no_response(api, connection_error):
    api.session.api_responses.append(connection_error)
    response_data = api.get_one(ContentType.employee, content_uid=1)
    assert response_data['status'] == RequestStatus.no_response
    assert 'unreachable' in response_data['error_description']


@pytest.mark.parametrize('status_code', [301, 400, 401, 404, 500, 503])
def test_http_status_other_than_ok(api, status_code):
    api.session.api_responses.append(FakeResponse('Oops', status_code))
    response_data = api.get_one(ContentType.employee, content_uid=1)
    assert response_data['status'] == RequestStatus.response_invalid
    assert str(status_code) in response_data['error_description']


@pytest.mark.parametrize('text', [
    '',
    '<html>Maintenance</html>',
    '[1, 2]',
    '"text"',
    'null',
    'a0123456789abcdefAAAA',
])
def test_response_that_is_not_a_json_object(api, text):
    api.session.api_responses.append(FakeResponse(text))
    response_data = api.get_one(ContentType.employee, content_uid=1)
    assert response_data['status'] == RequestStatus.response_json_invalid
    assert 'error_description' in response_data


def test_plain_response_is_accepted_if_crypt_key_is_given(make_api):
    api = make_api(crypt_key=CRYPT_KEY)
    api.session.api_responses.append(FakeResponse('{"status": 22}'))
    response_data = api.get_one(ContentType.employee, content_uid=1)
    assert response_data == {'status': RequestStatus.maintenance_in_progress}


def test_response_encrypted_with_another_key(make_api):
    api = make_api(
        crypt_key=CRYPT_KEY,
        session=FakeSession(crypt_key='z' * 32)
    )
    api.session.token_responses.append(
        FakeResponse('{"access_token": "token", "expires_in": 3600}')
    )
    api.session.api_responses.append(SUCCESS)
    response_data = api.get_one(ContentType.employee, content_uid=1)
    assert response_data['status'] == RequestStatus.response_json_invalid


def test_rejection_by_the_api_is_passed_on(api):
    rejection = {'status': RequestStatus.insufficient_access}
    api.session.api_responses.append(rejection)
    assert api.get_one(ContentType.employee, content_uid=1) == rejection
    assert len(api.session.api_requests) == 1


def test_failure_to_acquire_a_token_is_passed_on(make_api, connection_error):
    api = make_api()
    api.session.token_responses.append(connection_error)
    for response_data in (
        api.get_one(ContentType.employee, content_uid=1),
    ):
        assert response_data['status'] == RequestStatus.no_response
    assert api.session.api_requests == []


def test_missing_credentials(make_api):
    api = make_api(client_secret=None)
    calls = (
        lambda: api.get_one(ContentType.employee, content_uid=1),
        lambda: api.get_many(ContentType.employee, content_uids=[1, 2]),
        lambda: api.get_all_using_pagination(ContentType.employee),
        lambda: api.create(ContentType.employee, payload={'name': 'Jo'}),
        lambda: api.update(ContentType.employee, 1, payload={'name': 'Jo'}),
    )
    for call in calls:
        assert call()['status'] == RequestStatus.data_invalid
    assert api.session.token_requests == []
    assert api.session.api_requests == []


# Token handling.

def test_token_is_reused(api):
    api.session.api_responses.extend([SUCCESS, SUCCESS, SUCCESS])
    for _ in range(3):
        api.get_one(ContentType.employee, content_uid=1)
    assert len(api.session.token_requests) == 1
    assert len(api.session.api_requests) == 3


@pytest.mark.parametrize('status', [
    RequestStatus.token_invalid,
    RequestStatus.token_expired,
])
def test_rejected_token_is_renewed_and_request_is_sent_again(api, status):
    api.session.api_responses.extend([{'status': int(status)}, SUCCESS])
    response_data = api.get_one(ContentType.employee, content_uid=1)
    assert response_data == SUCCESS
    assert len(api.session.token_requests) == 2
    assert len(api.session.api_requests) == 2
    assert api.session.sent_data(0)['access_token'] == 'token_1'
    assert api.session.sent_data(1)['access_token'] == 'token_2'


def test_request_is_sent_again_only_once(api):
    rejection = {'status': int(RequestStatus.token_expired)}
    api.session.api_responses.extend([rejection, rejection, SUCCESS])
    assert api.get_one(ContentType.employee, content_uid=1) == rejection
    assert len(api.session.api_requests) == 2
    # The rejected token is not held on to.
    assert api.get_one(ContentType.employee, content_uid=1) == SUCCESS
    assert api.session.sent_data()['access_token'] == 'token_3'


def test_rejection_is_passed_on_if_token_can_not_be_renewed(make_api):
    # User credentials are discarded once a token was acquired.
    api = make_api(grant_type=GrantType.USER_CREDENTIALS)
    api.token.username = 'the_username'
    api.token.password = 'the_password'
    rejection = {'status': int(RequestStatus.token_expired)}
    api.session.api_responses.append(rejection)
    assert api.get_one(ContentType.employee, content_uid=1) == rejection
    assert len(api.session.token_requests) == 1
    assert len(api.session.api_requests) == 1


# Session.

def test_close(make_api):
    api = make_api()
    session = api.session
    api.close()
    assert session.closed is True
    assert api.session is not session
    assert api.token.session is api.session


def test_context_manager(make_api):
    session = FakeSession()
    with make_api(session=session) as api:
        api.session.api_responses.append(SUCCESS)
        assert api.get_one(ContentType.employee, content_uid=1) == SUCCESS
    assert session.closed is True
