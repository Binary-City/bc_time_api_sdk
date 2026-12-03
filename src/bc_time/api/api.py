from os.path import exists as path_exists
from pathlib import Path
from json import dumps as json_dumps
from logging import getLogger
from requests import codes as requests_status_codes
from requests.exceptions import RequestException
from configparser import ConfigParser, Error as ConfigParserError
from bc_time.system.encryption.crypt import Crypt
from bc_time.system.validate import Validate
from bc_time.requests.base import Base as RequestsBase
from bc_time.oauth2.token import Token
from bc_time.api.constants.api import Api as ApiConstant
from bc_time.api.enumerators.content_type import ContentType
from bc_time.api.enumerators.request_status import RequestStatus

logger = getLogger('bc_time')


class _RequestDataError(Exception):
    """Raised when the data of a request can not be serialised as JSON."""


class Api(RequestsBase):
    # Private
    __crypt = None
    __token = None

    # Public
    client_id = None
    client_secret = None
    crypt_key = None
    grant_type = None
    code = None
    private_key_file_path = None
    time_domain = None
    timeout = ApiConstant.DEFAULT_REQUEST_TIMEOUT

    @property
    def oauth2_token_url(self) -> str:
        return self.time_domain + ApiConstant.OAUTH2_TOKEN_URL_PATH

    @property
    def oauth2_authorise_url(self) -> str:
        return self.time_domain + ApiConstant.OAUTH2_AUTHORISE_URL_PATH

    @property
    def api_url(self) -> str:
        return self.time_domain + ApiConstant.API_URL_PATH

    @property
    def crypt(self) -> Crypt:
        if self.__crypt is None:
            self.__crypt = Crypt(key=self.crypt_key)
        return self.__crypt

    @property
    def token(self) -> Token:
        if self.__token is None:
            self.__token = Token(
                client_id=self.client_id,
                client_secret=self.client_secret,
                crypt_key=self.crypt_key,
                grant_type=self.grant_type,
                code=self.code,
                private_key_file_path=self.private_key_file_path,
                oauth2_token_url=self.oauth2_token_url,
                timeout=self.timeout
            )
        return self.__token

    def __init__(self, client_id: str = None, client_secret: str = None, crypt_key: str = None, grant_type: str = None, code: str = None, private_key_file_path: str = None, time_domain: str = None, timeout: float = None) -> None:
        self.__init_config_from_file()
        if client_id is not None:
            self.client_id = client_id
        if client_secret is not None:
            self.client_secret = client_secret
        if crypt_key is not None:
            self.crypt_key = crypt_key
        if grant_type is not None:
            self.grant_type = grant_type
        if code is not None:
            self.code = code
        if private_key_file_path is not None:
            self.private_key_file_path = private_key_file_path
        if time_domain is not None:
            self.time_domain = time_domain
        if timeout is not None:
            self.timeout = timeout
        # The config file yields a str; the constructor may yield an int. A
        # value that can not be used (also zero or negative) is replaced by
        # the default.
        self.timeout = self._get_timeout(self.timeout)
        if self.crypt_key is not None:
            # A configuration mistake that is best caught early.
            self.crypt.validate_key()
        self.__init_time_domain()
        self.token.crypt = self.crypt
        self.token.session = self.session

    def close(self) -> None:
        """Close the session; a new one is created when next needed.

        The token is kept on the session of this object. Without this the
        token would continue to use the closed session, which reconnects on
        the next token request and would then never be closed.
        """
        super().close()
        if self.__token is not None:
            self.__token.session = self.session

    def __init_config_from_file(self, file_path: str = '.bc_time/config', section: str = 'default') -> None:
        time_config_file_path = self.__get_time_config_file_path(file_path=file_path)
        if time_config_file_path is None:
            return
        # Interpolation is disabled, as a % is a valid character in a value
        # such as client_secret or crypt_key.
        config_parser = ConfigParser(
            inline_comment_prefixes=';',
            interpolation=None
        )
        try:
            config_parser.read(time_config_file_path)
        except (ConfigParserError, UnicodeDecodeError) as exception:
            logger.warning("Could not parse the config file at '%s'; ignoring it: %s", time_config_file_path, exception)
            return
        if section not in config_parser:
            return
        config_data_keys_and_attributes = ['client_id', 'client_secret', 'crypt_key', 'grant_type', 'private_key_file_path', 'time_domain', 'timeout']
        for config_data_key_or_attribute in config_data_keys_and_attributes:
            if config_data_key_or_attribute in config_parser[section]:
                setattr(
                    self,
                    config_data_key_or_attribute,
                    config_parser[section][config_data_key_or_attribute]
                )

    def __get_time_config_file_path(self, file_path: str) -> str|None:
        time_config_file_path = f'{str(Path.home())}/{file_path}'
        if  path_exists(time_config_file_path):
            return time_config_file_path
        # Legacy code - accommodate previous config filename.
        time_config_file_path = f'{str(Path.home())}/.bc_time/credentials'
        return time_config_file_path if path_exists(time_config_file_path) else None

    def __init_time_domain(self) -> None:
        if self.time_domain is None:
            self.time_domain = ApiConstant.TIME_DOMAIN
        if not self.time_domain.startswith(('https://', 'http://')):
            self.time_domain = f'https://{self.time_domain}'
        self.time_domain = self.time_domain.rstrip('/')

    def create(
        self,
        content_type_id: ContentType,
        payload: dict,
        content_uid: int | str = None
    ) -> dict:
        return self.__perform_request(
            'post',
            'data',
            lambda: self.__get_create_or_update_data(
                content_type_id=content_type_id,
                payload=payload,
                content_uid=content_uid
            )
        )

    def update(
        self,
        content_type_id: ContentType,
        content_uid: int | str,
        payload: dict
    ) -> dict:
        return self.__perform_request(
            'post',
            'data',
            lambda: self.__get_create_or_update_data(
                content_type_id=content_type_id,
                payload=payload,
                content_uid=content_uid
            )
        )

    def __perform_request(
        self,
        http_method: str,
        request_data_keyword: str,
        get_request_data
    ) -> dict:
        """Send a request to the API, with a valid token.

        If the API rejects the token (e.g. it was revoked, or it expired
        sooner than expected), a new token is acquired and the request is
        sent once more. get_request_data is called for every attempt, as the
        data of a request contains the token.
        """
        response_data = None
        for _ in range(2):
            token_acquired, token_response_data = self.token.request_token()
            if not token_acquired:
                # If the token was rejected and could not be renewed (e.g.
                # user credentials are discarded once used), the rejection
                # is what the caller needs to know about.
                if response_data is not None:
                    return response_data
                return token_response_data
            try:
                request_data = get_request_data()
            except _RequestDataError as exception:
                return self._get_error_response_data(
                    request_status=RequestStatus.data_invalid,
                    error_description=str(exception)
                )
            response_data = self.__send_api_request(
                http_method,
                **{request_data_keyword: request_data}
            )
            status = response_data.get('status')
            if status not in ApiConstant.TOKEN_REJECTED_STATUSES:
                break
            logger.info('The API rejected the token (status %s).', status)
            self.token.invalidate()
        return response_data

    def __send_api_request(self, http_method: str, **request_kwargs) -> dict:
        try:
            request_response = self.session.request(
                method=http_method,
                url=self.api_url,
                timeout=self._get_timeout(self.timeout),
                **request_kwargs
            )
        except RequestException as exception:
            logger.warning('No response from the API: %s', exception)
            return self._get_error_response_data(
                request_status=RequestStatus.no_response,
                error_description=f'No response from the API: {exception}'
            )
        if request_response.status_code != requests_status_codes.ok:
            return self._get_error_response_data(
                request_status=RequestStatus.response_invalid,
                error_description=(
                    'The API request failed with HTTP status'
                    f' {request_response.status_code}.'
                )
            )
        return self._get_response_data(request_response.text)

    def __get_create_or_update_data(
        self,
        content_type_id: ContentType,
        payload: dict,
        content_uid: int | str = None
    ) -> dict:
        data = {'content_type_id': int(content_type_id)}
        if content_uid:  # Will be omitted if performing POST (1 new object).
            data['content_uid'] = content_uid
        if payload:
            if content_uid != ApiConstant.UID_POST_MANY:
                data.update(payload)
            else:
                data['data'] = payload
        return self.__get_request_data(data)

    def __get_request_data(self, data: dict) -> dict:
        """Return data as it is to be sent to the API, token included."""
        request_data = {'access_token': self.token.token}
        if self.crypt_key is None:
            request_data.update(data)
            return request_data
        try:
            json_data = json_dumps(data)
        except (TypeError, ValueError) as exception:
            raise _RequestDataError(
                'The request data could not be serialised as JSON:'
                f' {exception}'
            ) from exception
        request_data['data'] = self.crypt.encrypt(json_data)
        return request_data

    def get_all_using_pagination(
        self,
        content_type_id: ContentType,
        content_uid: int = ApiConstant.UID_GET_ALL,
        filters: dict = None,
        page: int = 1,
        row_count: int = ApiConstant.DEFAULT_ROW_COUNT
    ) -> dict:
        return self.__perform_request(
            'get',
            'params',
            lambda: self.__get_request_params(
                content_type_id=content_type_id,
                content_uids=[content_uid],
                filters=filters,
                page=page,
                row_count=row_count
            )
        )

    def get_one(
        self,
        content_type_id: ContentType,
        content_uid: int | str
    ) -> dict:
        return self.__perform_request(
            'get',
            'params',
            lambda: self.__get_request_params(
                content_type_id=content_type_id,
                content_uids=[content_uid]
            )
        )

    def get_many(
        self,
        content_type_id: ContentType,
        content_uids: list
    ) -> dict:
        if not content_uids:
            return self._get_error_response_data(
                request_status=RequestStatus.uid_invalid,
                error_description=(
                    'content_uids must contain at least one content UID.'
                )
            )
        return self.__perform_request(
            'get',
            'params',
            lambda: self.__get_request_params(
                content_type_id=content_type_id,
                content_uids=content_uids
            )
        )

    def __get_request_params(
        self,
        content_type_id: ContentType,
        content_uids: list = None,
        filters: dict = None,
        page: int = None,
        row_count: int = None
    ) -> dict:
        if len(content_uids) == 1:
            content_uid = content_uids[0]
        else:
            content_uid = ','.join(
                str(content_uid) for content_uid in content_uids
            )
        data = {
            'content_type_id': int(content_type_id),
            'content_uid': content_uid,
        }
        if self.__can_paginate(page, row_count):
            data['page'] = page
            data['row_count'] = self.__get_row_count(row_count)
        if filters is not None:
            data.update(filters)
        return self.__get_request_data(data)

    def __get_row_count(self, row_count: int) -> int:
        """Return row_count, limited to the maximum that the API allows."""
        if int(str(row_count)) <= ApiConstant.MAX_ROW_COUNT:
            return row_count
        logger.warning(
            'A row_count of %s exceeds the maximum of %s that the API allows;'
            ' using the maximum.',
            row_count,
            ApiConstant.MAX_ROW_COUNT
        )
        return ApiConstant.MAX_ROW_COUNT

    def __can_paginate(self, page: int, row_count: int) -> bool:
        if not Validate.is_numeric(page, min=1):
            return False
        return Validate.is_numeric(row_count, min=1)
