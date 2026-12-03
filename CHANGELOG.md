# Changelog

All notable changes to bc_time are documented in this file. Releases prior to 9.0.0 are not documented here.

## 9.0.0 (unreleased)

Changes are relative to 8.3.0. Entries marked with *(since 9.0.0b2)* were made after the second beta.

### Upgrading from 8.x

* **Failures are returned as a Dictionary, not as None.** Every API method now always returns a Dictionary with a `status` key. Code that checks for failure with `if response_data is None` or `if not response_data` will treat a failure as a success, and should check `response_data['status'] == bc_time.RequestStatus.success` instead.
* **`bc_time.api.objects.object_base.ObjectBase` was removed.** Use `ObjectBaseRead` and/or `ObjectBaseWrite` instead. Code that only uses the objects exported by `bc_time` (e.g. `bc_time.Employees`) is not affected.
* **A `crypt_key` must be exactly 32 bytes long.** A `ValueError` is raised as soon as `bc_time.Api` is created with a `crypt_key` of any other length (or a `TypeError` if it is not a str), also when the `crypt_key` comes from the config file. *(since 9.0.0b2; the betas accepted 16 and 24 bytes as well, and raised or returned `data_invalid` depending on the grant type)*
* **HTTP requests time out after 30 seconds by default.** Previously a request would wait indefinitely. See `timeout` below.
* The minimum versions of the dependencies are now `cryptography>=43.0` and `requests>=2.32`.

### Added

* `timeout` - the no. of seconds to wait for HTTP responses from the API - as a parameter of `bc_time.Api`, and as an option in the config file. Defaults to 30; a value that can not be used falls back on the default, with a warning.
* `error_description` in the Dictionary that is returned, whenever a failure was detected by the SDK itself.
* The statuses `RequestStatus.no_response`, `RequestStatus.response_invalid` and `RequestStatus.response_json_invalid` are now used by the SDK, for a request that could not reach the API (or timed out), an HTTP status other than 200, and a response that could not be parsed (or decrypted) as JSON.
* HTTP connections are reused by means of a session. `bc_time.Api` has a `close` method and can be used as a context manager (`with bc_time.Api() as api:`).
* `bc_time.MobileAttendanceDevices`.
* Diagnostics are logged to the `bc_time` logger, via Python's standard logging module.
* A token that the API rejects (`RequestStatus.token_invalid` or `RequestStatus.token_expired`) is discarded and renewed, and the request is sent once more. Previously the rejected token was reused until the SDK deemed it expired. *(since 9.0.0b2)*
* A token is renewed 30 seconds before it expires, so that it does not expire while a request is on its way to the API. *(since 9.0.0b2)*
* `Token.invalidate`, to discard the current token. *(since 9.0.0b2)*
* `Crypt.encrypt` and `Crypt.decrypt` accept the data as an argument, and `Crypt.validate_key`. *(since 9.0.0b2)*
* A test suite; see the README. *(since 9.0.0b2)*

### Changed

* A `row_count` greater than the maximum of 100 is limited to 100 (with a warning). Previously both `page` and `row_count` were then silently left out of the request, which returned the first page regardless of the page that was requested. *(since 9.0.0b2)*
* A `bc_time.Api` object can be shared between threads: encryption no longer keeps the data on the shared `Crypt` object (which caused requests of one thread to be sent with the data of another), and only one thread at a time requests a token. *(since 9.0.0b2)*
* Request data that can not be serialised as JSON (e.g. a datetime in a payload, when a `crypt_key` is used) is reported as `RequestStatus.data_invalid`, instead of raising a `TypeError`. *(since 9.0.0b2)*
* A token request that is rejected without a `status` is given the status `RequestStatus.response_invalid`, so that `status` can always be relied upon. *(since 9.0.0b2)*
* The initialisation vector for encryption is generated with Python's `secrets` module.
* `get_many` without any content UIDs returns `RequestStatus.uid_invalid`, without sending a request.

### Fixed

* `get_one`, `get_many` and `get_all_using_pagination` sent a request to the API even if no token could be acquired.
* An unhandled exception when the API could not be reached, e.g. no internet connection.
* An unhandled exception when a response could not be decrypted, e.g. due to an incorrect `crypt_key`.
* An unhandled exception when the private key file (grant type JWT bearer) was missing or invalid.
* An unhandled exception when the token response contained an invalid `expires_in`.
* An unhandled exception when the config file could not be parsed; the config file is then ignored, with a warning.
* A trailing slash was not removed from `time_domain`.
* A `%` in a value in the config file (e.g. in `client_secret` or `crypt_key`) raised an `InterpolationSyntaxError` when `bc_time.Api` was created. *(since 9.0.0b2)*
* A config file that is not valid UTF-8 raised a `UnicodeDecodeError` when `bc_time.Api` was created. *(since 9.0.0b2)*
* `Crypt`: data that is not a str raised a `TypeError`; it is now refused (numbers are encrypted as text), and decrypting it yields None. *(since 9.0.0b2)*
