"""Repeat a physical request transaction only after a database rollback."""

from time import sleep

from fastapi import HTTPException
from psycopg.errors import DeadlockDetected, SerializationFailure

from .database import consistent_transaction

RETRY_DELAYS = (0.025, 0.050, 0.100)
CONFLICTS = (SerializationFailure, DeadlockDetected)


def retry_transaction(transaction, *args):
    """The callable must include the commit and release the connection before a delay."""
    for delay in RETRY_DELAYS:
        try:
            return transaction(*args)
        except CONFLICTS:
            sleep(delay)
    return transaction(*args)


def _attempt(operation, *args):
    with consistent_transaction() as connection:
        return operation(*args, connection)


def execute_command(operation, *args):
    """Use the original input and a new serializable transaction for each attempt."""
    try:
        return retry_transaction(_attempt, operation, *args)
    except CONFLICTS as error:
        raise HTTPException(409, detail={"code": "request_busy"}) from error
