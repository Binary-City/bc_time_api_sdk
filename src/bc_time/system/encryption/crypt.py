from base64 import b64decode as base64_decode, b64encode as base64_encode
from logging import getLogger
from secrets import choice as secrets_choice
from string import ascii_letters, digits
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import padding

logger = getLogger('bc_time')

# Tells an omitted argument apart from one that is None.
_UNSET = object()


class Crypt:
    # Constants
    # a = 1, b = 2..., A = 9, B = 10..., and etc.
    IV_START_VALUES = [
        'a', 'b', 'c', 'd', 'e', 'f', 'g', 'h',
        'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H',
    ]
    # BC Time encrypts with AES-256-CBC, hence a key of any other length
    # can not be used; AES would accept a key of 16 or 24 bytes, but the
    # result would be of no use to BC Time.
    KEY_LENGTH = 32
    IV_LENGTH = 16

    # Public
    key = None
    data = None

    def __init__(self, key=None, data=None) -> None:
        self.key = key
        self.data = data

    def encrypt(self, data=_UNSET) -> str | None:
        """Encrypt data, or the data attribute if data is omitted.

        Passing data as an argument does not touch the data attribute, which
        allows an instance to be shared between threads. Data that is passed
        is always the data that is used, also when it is None; falling back
        on the data attribute would encrypt the data of a previous call.
        """
        if data is _UNSET:
            data = self.data
        if self.key is None or data is None:
            return None
        key = self.validate_key()
        if isinstance(data, (int, float)) and not isinstance(data, bool):
            data = str(data)
        if not isinstance(data, str):
            logger.warning(
                'Could not encrypt data of type %s; a str is required.',
                type(data).__name__
            )
            return None
        iv, iv_start, iv_end = self.__get_iv_and_start_and_end()
        padder = padding.PKCS7(128).padder()
        data_to_encrypt = padder.update(str.encode(data)) + padder.finalize()
        cipher = Cipher(algorithms.AES(key), modes.CBC(str.encode(iv)))
        encryptor = cipher.encryptor()
        encrypted_data = encryptor.update(data_to_encrypt)
        encrypted_data += encryptor.finalize()
        encrypted_data = str(base64_encode(encrypted_data), 'utf-8')
        encrypted_data, equal_signs_count = self.__strip_equal_signs(
            encrypted_data
        )
        # This might result in no equal signs appended.
        return iv_start + encrypted_data + iv_end + '='*equal_signs_count

    def decrypt(self, data=_UNSET) -> str | None:
        """Decrypt data, or the data attribute if data is omitted.

        Passing data as an argument does not touch the data attribute, which
        allows an instance to be shared between threads. Data that is passed
        is always the data that is used, also when it is None; falling back
        on the data attribute would decrypt the data of a previous call.
        """
        if data is _UNSET:
            data = self.data
        if self.key is None or data is None:
            return None
        key = self.validate_key()
        # An encrypted value consists of at least the character that tells
        # where the IV is split, the IV itself, and some encrypted data.
        if not isinstance(data, str) or len(data) < self.IV_LENGTH + 2:
            return None
        iv, encrypted_data = self.__extract_iv(data)
        if iv is None or encrypted_data is None:
            return None
        try:
            encrypted_data = base64_decode(encrypted_data)
            cipher = Cipher(algorithms.AES(key), modes.CBC(str.encode(iv)))
            decryptor = cipher.decryptor()
            decrypted_padded_data = decryptor.update(encrypted_data)
            decrypted_padded_data += decryptor.finalize()
            unpadder = padding.PKCS7(128).unpadder()
            decrypted_data = unpadder.update(decrypted_padded_data)
            decrypted_data += unpadder.finalize()
            return str(decrypted_data, 'utf-8')
        except ValueError as exception:
            # Covers invalid base64, block-size mismatches, invalid padding
            # and non-UTF-8 plaintext - typically an incorrect crypt_key, or
            # data that was corrupted or tampered with in transit.
            logger.warning(
                'Could not decrypt data - the crypt_key is likely incorrect,'
                ' or the data was corrupted or tampered with: %s',
                exception
            )
            return None

    def validate_key(self) -> bytes:
        """Return the key as bytes.

        Raises a TypeError if the key is not a str, and a ValueError if the
        key is not of the length that BC Time requires.
        """
        if not isinstance(self.key, str):
            raise TypeError(
                f'crypt_key must be a str; got {type(self.key).__name__}.'
            )
        key = str.encode(self.key)
        if len(key) != self.KEY_LENGTH:
            raise ValueError(
                f'crypt_key must be {self.KEY_LENGTH} bytes long; got'
                f' {len(key)} bytes. Verify the crypt_key issued to you by BC'
                ' Time.'
            )
        return key

    def __extract_iv_start_length(
        self,
        data: str
    ) -> tuple[int | None, str | None]:
        first_char = data[:1]
        if first_char not in self.IV_START_VALUES:
            return None, None
        encrypted_data = data[1:]
        iv_start_length = self.IV_START_VALUES.index(first_char) + 1
        return iv_start_length, encrypted_data

    def __extract_iv(self, data: str) -> tuple[str | None, str | None]:
        iv_start_length, encrypted_data = self.__extract_iv_start_length(data)
        if iv_start_length is None or encrypted_data is None:
            return None, None
        iv_end_length = self.IV_LENGTH - iv_start_length
        encrypted_data, equal_signs_count = self.__strip_equal_signs(
            encrypted_data
        )
        iv = encrypted_data[:iv_start_length]
        encrypted_data = encrypted_data[iv_start_length:]
        if iv_end_length > 0:
            iv += encrypted_data[iv_end_length*-1:]
        encrypted_data_length = len(encrypted_data)
        encrypted_data = encrypted_data[:encrypted_data_length - iv_end_length]
        # This might result in no equal signs appended.
        encrypted_data += '='*equal_signs_count
        if len(iv) != self.IV_LENGTH:
            return None, None
        return iv, encrypted_data

    def __strip_equal_signs(self, encrypted_data: str) -> tuple[str, int]:
        stripped_data = encrypted_data.rstrip('=')
        return stripped_data, len(encrypted_data) - len(stripped_data)

    def __get_iv_and_start_and_end(self) -> tuple[str, str, str]:
        iv = self.__get_random_iv()
        start_length = self.__get_random_iv_start_length()
        start = self.IV_START_VALUES[start_length - 1] + iv[:start_length]
        end = iv[start_length:]
        return iv, start, end

    def __get_random_iv(self) -> str:
        return ''.join(
            secrets_choice(ascii_letters + digits)
            for _ in range(self.IV_LENGTH)
        )

    def __get_random_iv_start_length(self) -> int:
        start_value = secrets_choice(self.IV_START_VALUES)
        return self.IV_START_VALUES.index(start_value) + 1