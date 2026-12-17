"""Which kind of server this is.

`INSTANCE_PROFILE=customer` marks a server run for another company (not L&M): it starts blank, with none of
L&M's sections, fees, addresses or demo client, and its Transcription page shows plan access and costs
instead of provider details. Unset (the default) leaves a server exactly as it has always been.
"""
import os


def is_customer() -> bool:
    return os.environ.get('INSTANCE_PROFILE', '').strip().lower() == 'customer'
