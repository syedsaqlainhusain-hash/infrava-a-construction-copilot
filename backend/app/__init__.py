"""Infrava backend."""

import truststore

# Verify TLS against the operating system's certificate store instead of the
# fixed list of roots bundled inside certifi.
#
# Antivirus software and corporate proxies commonly terminate TLS and re-sign
# traffic with their own root. That root is installed in the OS store and
# nowhere else, so certifi-based verification fails on every outbound call with
# "unable to get local issuer certificate" -- which looks like a network fault
# but is a trust-store mismatch. Servers in a container see the same OS store a
# normal client would, so this is correct there too.
#
# Verification stays ON. This only changes where the trusted roots are read
# from; it is not a bypass, and nothing here disables certificate checking.
#
# It lives in the package __init__ because it must run before anything creates
# an SSL context, and because every entry point -- uvicorn, pytest, a future
# Celery worker -- imports `app` first.
truststore.inject_into_ssl()
