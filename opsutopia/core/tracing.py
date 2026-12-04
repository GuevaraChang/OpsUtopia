"""Correlation IDs without retaining chain-of-thought, raw requests or secrets."""

from contextvars import ContextVar
from contextlib import contextmanager
from uuid import uuid4

trace_id = ContextVar("ops_trace_id", default=None)


@contextmanager
def trace(ident=None):
    token = trace_id.set(ident or uuid4().hex)
    try:
        yield trace_id.get()
    finally:
        trace_id.reset(token)
