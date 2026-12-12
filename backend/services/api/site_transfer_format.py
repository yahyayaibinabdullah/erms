"""Read Wathiq Site files."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import (
    ConfigDict,
    PrivateAttr,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from .schemas import ApiModel
from .physical_spaces import SpaceType

MAX_BYTES = 32 * 1024 * 1024
MAX_SPACES = 50_000
TYPES = ("site", "building", "floor", "room", "bay", "row", "shelf", "slot")
Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
Code = Annotated[str, StringConstraints(min_length=1, pattern=r"^[^/]+$")]
Ref = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")]
Positive = Annotated[int, Field(gt=0, le=2147483647)]
DatabaseId = Annotated[int, Field(gt=0, le=9223372036854775807)]
Tag = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")]
Locale = dict[Literal["name", "description"], Text]


def fail(code, status=422, **parameters):
    raise HTTPException(status, detail=dict(code="transfer_" + code, **parameters))


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


class FileModel(ApiModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Definition(FileModel):
    ref: Ref
    code: Code
    name: Text
    translations: dict[Tag, Locale] | None
    deactivated: bool
    deactivation_reason: str | None

    @model_validator(mode="after")
    def valid_fields(self):
        if not self.code.strip() or (
            self.deactivated and not (self.deactivation_reason or "").strip()
        ):
            raise ValueError("Invalid code or deactivation reason")
        for fields in (self.translations or {}).values():
            if not fields or any(value != value.strip() for value in fields.values()):
                raise ValueError("Invalid translation")
        return self


class Hierarchy(Definition):
    levels: list[SpaceType] = Field(min_length=1, max_length=8)


class Node(Definition):
    parent: Ref | None
    type: SpaceType
    description: str | None
    storage_order: Positive
    security_code: Text | None


class Settings(FileModel):
    address: Text
    telephone: Text
    contact_email: Text | None
    box_usage: Literal["required", "optional", "not_used"]
    box_limit: Positive
    terminal_limit: Positive | None
    loan_days: Positive
    reminder_days_before: list[Annotated[int, Field(ge=0, le=2147483647)]]
    overdue_reminder_days: Positive
    escalation_days: Positive


class PackageFields(FileModel):
    format: Literal["wathiq.site"]
    site: Ref
    settings: Settings
    security_levels: dict[Text, Annotated[int, Field(ge=0, le=2147483647)]]
    spaces: list[Node] = Field(min_length=1, max_length=MAX_SPACES)


class LegacyPackage(PackageFields):
    version: Annotated[int, Field(ge=1, le=1)]
    hierarchy: Hierarchy


class Package(PackageFields):
    _source_version: int = PrivateAttr(default=2)
    version: Annotated[int, Field(ge=2, le=2)]
    levels: list[SpaceType] = Field(min_length=1, max_length=8)


class Choices(FileModel):
    creating_role_id: DatabaseId
    site_code: Code | None = None
    contact_id: DatabaseId | None = None
    security: dict[Text, DatabaseId] = Field(default_factory=dict)
    blank_security_id: DatabaseId | None = None
    blank_overrides: dict[Ref, DatabaseId] = Field(default_factory=dict)


def decode(raw, model):
    def distinct(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=distinct)
        if model is Package and isinstance(data, dict) and data.get("version") not in (1, 2):
            fail("version")
        if (
            model is Package
            and isinstance(data, dict)
            and isinstance(data.get("spaces"), list)
            and len(data["spaces"]) > MAX_SPACES
        ):
            fail("limit", 413)
        # PostgreSQL text cannot contain a zero byte or an unpaired surrogate.

        def check_text(value):
            if isinstance(value, str) and re.search(r"[\x00\ud800-\udfff]", value):
                raise ValueError("Invalid text")
            if isinstance(value, (dict, list)):
                for child in value:
                    check_text(child)
                    if isinstance(value, dict):
                        check_text(value[child])

        if re.search(rb"\\u(?:0000|[dD][89a-fA-F])", raw):
            check_text(data)
        if model is Package and isinstance(data, dict) and data.get("version") == 1:
            old = LegacyPackage.model_validate(data)
            if any(n.ref == old.hierarchy.ref for n in old.spaces):
                fail("structure")
            data = old.model_dump(exclude={"hierarchy"})
            data.update(version=2, levels=old.hierarchy.levels)
            if old.hierarchy.deactivated:
                for n in data["spaces"]:
                    if n["ref"] == old.site and not n["deactivated"]:
                        n.update(deactivated=True, deactivation_reason=old.hierarchy.deactivation_reason)
            package = Package.model_validate(data)
            package._source_version = 1
            return package
        return model.model_validate(data)
    except (ValueError, TypeError, RecursionError, ValidationError):
        fail("invalid")


class Tree:
    def __init__(self, package, file_hash):
        self.file_hash = file_hash
        self.package = package
        levels = package.levels
        if levels != [kind for kind in TYPES if kind in levels] or levels[0] != "site":
            fail("structure")
        if levels[-1] == "slot" and package.settings.box_usage == "not_used":
            fail("box_usage")
        self.nodes = {node.ref: node for node in package.spaces}
        self.root = self.nodes.get(package.site)
        if (
            not self.root
            or self.root.type != "site"
            or self.root.parent is not None
            or len(self.nodes) != len(package.spaces)
        ):
            fail("structure")
        self.by_type = defaultdict(list)
        self.counts = Counter()
        self.by_security = Counter()
        self.languages = set()
        siblings = set()
        for node in package.spaces:
            parent = self.nodes.get(node.parent)
            if node.type not in levels or (
                node != self.root
                and (
                    node.type == "site"
                    or not parent
                    or parent.type != levels[levels.index(node.type) - 1]
                )
            ):
                fail("structure", ref=node.ref)
            sibling = (node.parent, node.code.lower())
            if sibling in siblings:
                fail("duplicate", ref=node.ref)
            siblings.add(sibling)
            self.by_type[node.type].append(node)
            self.counts[node.type] += 1
            self.by_security[node.security_code] += 1
            self.languages.update(node.translations or {})
        codes = set(self.by_security) - {None}
        if (
            codes != set(package.security_levels)
            or (codes and None in self.by_security)
            or len({c.lower() for c in codes}) != len(codes)
        ):
            fail("invalid_references")
        if len(set(package.security_levels.values())) != len(codes):
            fail("invalid_references")
        for node in package.spaces:
            if (
                node.parent
                and node.security_code
                and package.security_levels[node.security_code]
                > package.security_levels[self.nodes[node.parent].security_code]
            ):
                fail("ceiling", ref=node.ref)
        self.ordered = [
            n
            for kind in levels
            for n in sorted(
                self.by_type[kind],
                key=lambda n: (n.parent or "", n.storage_order, n.ref),
            )
        ]
