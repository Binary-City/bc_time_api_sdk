from bc_time.api.enumerators.request_status import RequestStatus


class Api:
    TIME_DOMAIN = 'time-v2.bcity.me'
    OAUTH2_TOKEN_URL_PATH = '/oauth2/token/'
    OAUTH2_AUTHORISE_URL_PATH = '/oauth2/authorise/'
    API_URL_PATH = '/api/'
    # The maximum no. of rows the API allows to be retrieved at a time.
    MAX_ROW_COUNT = 100
    DEFAULT_ROW_COUNT = MAX_ROW_COUNT
    # Seconds to wait for the server before giving up on an HTTP request.
    DEFAULT_REQUEST_TIMEOUT = 30.0
    # A token is renewed this no. of seconds before it expires, so that it
    # does not expire while a request is on its way to the API.
    TOKEN_EXPIRE_MARGIN = 30
    # The API's way of saying that a new token is required.
    TOKEN_REJECTED_STATUSES = (
        RequestStatus.token_invalid,
        RequestStatus.token_expired,
    )
    UID_GET_ALL = -1
    UID_POST_MANY = -2