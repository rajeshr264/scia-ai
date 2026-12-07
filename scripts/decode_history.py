# SPDX-FileCopyrightText: 2026 Rajesh Personal Projects
# SPDX-License-Identifier: MIT
"""Print a triage workflow's history with every payload decrypted. Laptop debugging only.

    uv run python scripts/decode_history.py <workflow ID>            # decoded
    uv run python scripts/decode_history.py <workflow ID> --raw      # as stored: ciphertext

Needs SCIA_CODEC_KEY and a port-forward to Temporal (k8s/README.md). The output can hold
patient text (synthetic here): never paste it into an issue, a log or a commit."""

import argparse
import asyncio
import os
from collections.abc import Iterator

from google.protobuf.message import Message
from temporalio.api.common.v1 import Payload
from temporalio.client import Client

from scia.triage.codec import EncryptionCodec, key_from_env


def payloads_in(msg: Message) -> Iterator[Payload]:
    """Every Payload message inside msg, at any depth, including map values."""
    for field, value in msg.ListFields():
        if field.message_type is None:
            continue
        if field.message_type.GetOptions().map_entry:
            items = list(value.values())
        elif field.is_repeated:  # protobuf 6+: FieldDescriptor.label is gone
            items = list(value)
        else:
            items = [value]
        for item in items:
            if not isinstance(item, Message):
                continue
            if item.DESCRIPTOR.full_name == "temporal.api.common.v1.Payload":
                yield item
            else:
                yield from payloads_in(item)


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("workflow_id")
    p.add_argument("--raw", action="store_true", help="show payloads as stored")
    args = p.parse_args()
    key, key_id = key_from_env(os.environ)
    codec = EncryptionCodec(key, key_id)
    # No data converter on this client: history comes back exactly as the server holds it.
    client = await Client.connect(os.environ.get("SCIA_TEMPORAL_ADDRESS", "localhost:7233"))
    history = await client.get_workflow_handle(args.workflow_id).fetch_history()
    for event in history.events:
        kind = event.WhichOneof("attributes") or "?"
        for payload in payloads_in(event):
            if not args.raw:
                [plain] = await codec.decode([payload])
                payload.CopyFrom(plain)
            text = payload.data[:160].decode("utf-8", errors="replace")
            print(f"{event.event_id:>4} {kind.removesuffix('_event_attributes'):<36} {text}")


if __name__ == "__main__":
    asyncio.run(main())
