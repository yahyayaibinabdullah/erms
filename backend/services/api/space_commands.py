"""Identify repeated confirmations within a space transaction."""
import hashlib
import json
from uuid import UUID

from fastapi import HTTPException
from psycopg.types.json import Jsonb


class SpaceCommand:
    def __init__(self, connection, key: UUID | None, operation: str, inputs: dict):
        self.connection = connection
        self.key = key
        self.operation = operation
        self.previous = None
        encoded = json.dumps(inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        self.digest = hashlib.sha256(encoded.encode()).hexdigest()
        if key is None:
            return
        connection.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 58431))", (str(key),),
        )
        row = connection.execute(
            """SELECT operation,input_digest,result FROM space_command_receipts
               WHERE actor_user_id=current_user_id() AND command_id=%s""", (key,),
        ).fetchone()
        if row is not None:
            if (row["operation"], row["input_digest"]) != (operation, self.digest):
                raise HTTPException(409, detail="This confirmation belongs to another operation")
            self.previous = row["result"]
        connection.execute("SELECT set_config('app.correlation_id',%s,true)", (str(key),))

    def finish(self, result: dict):
        if self.key is not None:
            self.connection.execute(
                """INSERT INTO space_command_receipts(actor_user_id,command_id,operation,input_digest,result)
                   VALUES(current_user_id(),%s,%s,%s,%s)""",
                (self.key, self.operation, self.digest, Jsonb(result)),
            )
