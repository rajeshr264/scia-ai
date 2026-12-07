"""The payload codec (spec rule 12, ADR-017): every payload and failure message is
encrypted with AES-256-GCM before it leaves the process, so Temporal history holds no
readable patient text. The key is never in git."""

import base64
import dataclasses
import os
from collections.abc import Mapping, Sequence

import temporalio.converter
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from temporalio.api.common.v1 import Payload
from temporalio.converter import PayloadCodec

ENCODING = b"binary/encrypted"
KEY_VAR = "SCIA_CODEC_KEY"
KEY_ID_VAR = "SCIA_CODEC_KEY_ID"


class EncryptionCodec(PayloadCodec):
    def __init__(self, key: bytes, key_id: str) -> None:
        if len(key) != 32:
            raise ValueError("the codec key must be 32 bytes")
        self._aead = AESGCM(key)
        self._key_id = key_id.encode()

    async def encode(self, payloads: Sequence[Payload]) -> list[Payload]:
        out = []
        for p in payloads:
            nonce = os.urandom(12)
            sealed = nonce + self._aead.encrypt(nonce, p.SerializeToString(), None)
            out.append(Payload(metadata={"encoding": ENCODING,
                                         "encryption-key-id": self._key_id}, data=sealed))
        return out

    async def decode(self, payloads: Sequence[Payload]) -> list[Payload]:
        out = []
        for p in payloads:
            if p.metadata.get("encoding") != ENCODING:
                out.append(p)
                continue
            if p.metadata.get("encryption-key-id") != self._key_id:
                raise ValueError("cannot decrypt: payload was sealed with another key ID")
            try:
                plain = self._aead.decrypt(p.data[:12], p.data[12:], None)
            except InvalidTag:
                raise ValueError("cannot decrypt: wrong key or damaged payload") from None
            out.append(Payload.FromString(plain))
        return out


def data_converter(key: bytes, key_id: str) -> temporalio.converter.DataConverter:
    """The default converter plus the codec; failure messages are encoded too."""
    return dataclasses.replace(
        temporalio.converter.default(),
        payload_codec=EncryptionCodec(key, key_id),
        failure_converter_class=temporalio.converter.DefaultFailureConverterWithEncodedAttributes,
    )


def key_from_env(environ: Mapping[str, str]) -> tuple[bytes, str]:
    """The key and its ID. Missing or not 32 bytes: ValueError, so a worker won't start."""
    raw = environ.get(KEY_VAR)
    if not raw:
        raise ValueError(f"{KEY_VAR} is not set")
    key = base64.b64decode(raw)
    if len(key) != 32:
        raise ValueError(f"{KEY_VAR} must decode to 32 bytes")
    return key, environ.get(KEY_ID_VAR, "k1")
