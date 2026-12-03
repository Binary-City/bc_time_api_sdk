import threading
from base64 import b64encode

import pytest
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from bc_time.system.encryption.crypt import Crypt

from conftest import CRYPT_KEY


def encrypt_with_iv_split(data: str, iv: str, start_length: int) -> str:
    """Encrypt as BC Time does, with the IV split at a given position."""
    padder = padding.PKCS7(128).padder()
    padded_data = padder.update(data.encode()) + padder.finalize()
    encryptor = Cipher(
        algorithms.AES(CRYPT_KEY.encode()),
        modes.CBC(iv.encode())
    ).encryptor()
    encoded = b64encode(
        encryptor.update(padded_data) + encryptor.finalize()
    ).decode()
    stripped = encoded.rstrip('=')
    return (
        Crypt.IV_START_VALUES[start_length - 1]
        + iv[:start_length]
        + stripped
        + iv[start_length:]
        + '=' * (len(encoded) - len(stripped))
    )


@pytest.mark.parametrize('data', [
    '',
    'a',
    'exactly 16 bytes',
    '{"content_type_id": 22, "content_uid": -1}',
    'Ünïcödé — ✓',
    'x' * 5000,
])
def test_round_trip(data):
    crypt = Crypt(key=CRYPT_KEY)
    for _ in range(50):  # The IV, and where it is split, is random.
        assert crypt.decrypt(crypt.encrypt(data)) == data


@pytest.mark.parametrize('start_length', range(1, Crypt.IV_LENGTH + 1))
@pytest.mark.parametrize('data', ['', 'ab', 'abc', 'abcd', 'x' * 16])
def test_decrypt_for_every_iv_split_and_padding(start_length, data):
    encrypted_data = encrypt_with_iv_split(
        data,
        iv='0123456789abcdef',
        start_length=start_length
    )
    assert Crypt(key=CRYPT_KEY).decrypt(encrypted_data) == data


def test_encrypted_value_format():
    encrypted_data = Crypt(key=CRYPT_KEY).encrypt('abc')
    assert encrypted_data[0] in Crypt.IV_START_VALUES
    # Any base64 padding is moved to the very end.
    assert '=' not in encrypted_data.rstrip('=')


def test_encrypt_differs_per_call():
    crypt = Crypt(key=CRYPT_KEY)
    assert crypt.encrypt('abc') != crypt.encrypt('abc')


def test_data_attribute_is_used_if_data_is_omitted():
    crypt = Crypt(key=CRYPT_KEY, data='abc')
    encrypted_data = crypt.encrypt()
    assert crypt.data == 'abc'
    crypt.data = encrypted_data
    assert crypt.decrypt() == 'abc'
    assert crypt.decrypt() == 'abc'  # The data is left as is.


def test_data_argument_does_not_touch_data_attribute():
    crypt = Crypt(key=CRYPT_KEY, data='attribute')
    encrypted_data = crypt.encrypt('argument')
    assert crypt.data == 'attribute'
    assert crypt.decrypt(encrypted_data) == 'argument'
    assert crypt.data == 'attribute'


def test_none_argument_does_not_fall_back_on_data_of_previous_call():
    crypt = Crypt(key=CRYPT_KEY, data='previous')
    assert crypt.encrypt(None) is None
    crypt.data = crypt.encrypt('previous')
    assert crypt.decrypt(None) is None


def test_no_key_yields_none():
    crypt = Crypt(key=None, data='abc')
    assert crypt.encrypt() is None
    assert crypt.decrypt() is None


@pytest.mark.parametrize('key', ['', 'short', 'k' * 16, 'k' * 24, 'k' * 33])
def test_key_of_incorrect_length_raises_value_error(key):
    crypt = Crypt(key=key, data='abc')
    with pytest.raises(ValueError, match='32 bytes'):
        crypt.encrypt()
    with pytest.raises(ValueError, match='32 bytes'):
        crypt.decrypt()
    with pytest.raises(ValueError, match='32 bytes'):
        crypt.validate_key()


def test_key_length_is_measured_in_bytes():
    # 32 characters, but 33 bytes.
    with pytest.raises(ValueError):
        Crypt(key='é' + 'k' * 31).validate_key()


@pytest.mark.parametrize('key', [b'k' * 32, 32, ['k'] * 32])
def test_key_that_is_not_a_str_raises_type_error(key):
    with pytest.raises(TypeError):
        Crypt(key=key).validate_key()


def test_validate_key_returns_bytes():
    assert Crypt(key=CRYPT_KEY).validate_key() == CRYPT_KEY.encode()


@pytest.mark.parametrize('data, expected', [(123, '123'), (1.5, '1.5')])
def test_encrypt_number_as_str(data, expected):
    crypt = Crypt(key=CRYPT_KEY)
    assert crypt.decrypt(crypt.encrypt(data)) == expected


@pytest.mark.parametrize('data', [True, False, b'abc', ['abc'], {'a': 1}])
def test_encrypt_refuses_data_that_is_not_text(data):
    assert Crypt(key=CRYPT_KEY).encrypt(data) is None


@pytest.mark.parametrize('data', [
    '',
    'a',
    'H0123456789abcdef',  # No encrypted data to go with the IV.
    '{"status": 1, "data": []}',  # Plain JSON.
    'not encrypted, and does not start with a valid character',
    'a' + '!' * 40,  # Not base64.
    'a0123456789abcdefAAAA',  # Not a multiple of the block size.
    b'a0123456789abcdefAAAA',
    123,
    ['a'],
])
def test_decrypt_of_invalid_data_yields_none(data):
    assert Crypt(key=CRYPT_KEY).decrypt(data) is None


def test_decrypt_with_incorrect_key_yields_none():
    encrypted_data = Crypt(key=CRYPT_KEY).encrypt('{"status": 1}')
    crypt = Crypt(key='z' * Crypt.KEY_LENGTH)
    for _ in range(20):
        assert crypt.decrypt(encrypted_data) != '{"status": 1}'


def test_decrypt_of_tampered_data_does_not_raise():
    encrypted_data = Crypt(key=CRYPT_KEY).encrypt('x' * 100)
    tampered_data = encrypted_data[:30] + 'AAAA' + encrypted_data[34:]
    assert Crypt(key=CRYPT_KEY).decrypt(tampered_data) != 'x' * 100


def test_instance_can_be_shared_between_threads():
    crypt = Crypt(key=CRYPT_KEY)
    failures = []

    def encrypt_and_decrypt(character: str) -> None:
        data = character * 200
        for _ in range(300):
            encrypted_data = crypt.encrypt(data)
            if crypt.decrypt(encrypted_data) != data:
                failures.append(character)

    threads = [
        threading.Thread(target=encrypt_and_decrypt, args=(character,))
        for character in 'abcdefgh'
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not failures
