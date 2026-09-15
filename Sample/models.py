"""Pydantic models = the executable schema (v1.2). Shape/type validation lives here;
cross-field UML rules live in lint.py."""
from __future__ import annotations
import re
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, field_validator

SCHEMA_VERSION = "1.2"
PRIMITIVES = {"UUID", "String", "int", "long", "double", "float", "decimal", "boolean", "Date", "DateTime"}

ID_RE = {
    "actor": r"^a\d+$", "uc": r"^uc\d+$", "class": r"^c\d+$",
    "ucrel": r"^r\d+$", "clrel": r"^e\d+$", "con": r"^k\d+$", "sample": r"^sample_\d{3}$",
}
PASCAL = re.compile(r"^[A-Z][A-Za-z0-9]*$")
CAMEL = re.compile(r"^[a-z][A-Za-z0-9]*$")
UPPER = re.compile(r"^[A-Z][A-Z0-9_]*$")
MULT = re.compile(r"^(\d+|\*)(\.\.(\d+|\*))?$")
TYPE_RE = re.compile(r"^(List<)?([A-Z][A-Za-z0-9]*|int|long|double|float|decimal|boolean)>?$")

Visibility = Literal["public", "private", "protected", "package"]
Category = Literal["precondition", "postcondition", "invariant", "derivation", "uniqueness", "authorization"]
UcRelType = Literal["association", "include", "extend", "generalization"]
ClRelType = Literal["association", "aggregation", "composition", "inheritance", "realization", "dependency"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def _id(kind):
    def v(cls, s):
        if not re.match(ID_RE[kind], s): raise ValueError(f"bad {kind} id format {s!r}")
        return s
    return v


def _nonempty(s):
    if not s.strip(): raise ValueError("must not be blank")
    return s


class Actor(Strict):
    id: StrictStr
    name: StrictStr
    kind: Literal["primary", "secondary"]
    _v_id = field_validator("id")(_id("actor"))
    _v_name = field_validator("name")(_nonempty)


class UseCase(Strict):
    id: StrictStr
    name: StrictStr
    description: StrictStr
    _v_id = field_validator("id")(_id("uc"))
    _v_name = field_validator("name")(_nonempty)
    _v_desc = field_validator("description")(_nonempty)


class UcRelation(Strict):
    id: StrictStr
    type: UcRelType
    from_: StrictStr = Field(alias="from")
    to: StrictStr
    condition: Optional[StrictStr] = None
    _v_id = field_validator("id")(_id("ucrel"))


class Constraint(Strict):
    id: StrictStr
    target: StrictStr
    category: Category
    text: StrictStr
    _v_id = field_validator("id")(_id("con"))
    _v_text = field_validator("text")(_nonempty)


class SystemBox(Strict):
    name: StrictStr
    _v_name = field_validator("name")(_nonempty)


class UseCaseDiagram(Strict):
    schemaVersion: Literal["1.2"]
    system: SystemBox
    actors: List[Actor]
    useCases: List[UseCase]
    relations: List[UcRelation]
    constraints: List[Constraint]


def _type(s):
    if not TYPE_RE.match(s): raise ValueError(f"type {s!r} is not a primitive, a ClassName or List<...>")
    return s


class Attribute(Strict):
    name: StrictStr
    type: StrictStr
    visibility: Visibility
    isStatic: Optional[StrictBool] = None
    isNullable: Optional[StrictBool] = None
    isDerived: Optional[StrictBool] = None
    defaultValue: Optional[StrictStr] = None
    _v_type = field_validator("type")(_type)


class Param(Strict):
    name: StrictStr
    type: StrictStr
    isNullable: Optional[StrictBool] = None
    _v_type = field_validator("type")(_type)

    @field_validator("name")
    @classmethod
    def v_name(cls, s):
        if not CAMEL.match(s): raise ValueError(f"param {s!r} not camelCase")
        return s


class Method(Strict):
    name: StrictStr
    returnType: StrictStr
    visibility: Visibility
    isStatic: Optional[StrictBool] = None
    params: List[Param]

    @field_validator("name")
    @classmethod
    def v_name(cls, s):
        if not CAMEL.match(s): raise ValueError(f"method {s!r} not camelCase")
        return s

    @field_validator("returnType")
    @classmethod
    def v_ret(cls, s):
        if s != "void" and not TYPE_RE.match(s): raise ValueError(f"returnType {s!r} invalid")
        return s


class Classifier(Strict):
    id: StrictStr
    name: StrictStr
    kind: Literal["class", "interface", "enum"]
    isAbstract: StrictBool
    attributes: List[Attribute]
    methods: List[Method]
    literals: Optional[List[StrictStr]] = None
    _v_id = field_validator("id")(_id("class"))

    @field_validator("name")
    @classmethod
    def v_name(cls, s):
        if not PASCAL.match(s): raise ValueError(f"class name {s!r} not PascalCase")
        return s


class ClRelation(Strict):
    id: StrictStr
    type: ClRelType
    from_: StrictStr = Field(alias="from")
    to: StrictStr
    fromMultiplicity: Optional[StrictStr] = None
    toMultiplicity: Optional[StrictStr] = None
    label: Optional[StrictStr] = None
    _v_id = field_validator("id")(_id("clrel"))

    @field_validator("label")
    @classmethod
    def v_label(cls, s):
        if s is not None and not s.strip(): raise ValueError("label must not be blank")
        return s

    @field_validator("fromMultiplicity", "toMultiplicity")
    @classmethod
    def v_mult(cls, s):
        if s is None: return s
        if not MULT.match(s): raise ValueError(f"bad multiplicity {s!r}")
        lo, _, hi = s.partition("..")
        if hi and (lo == "*" or (hi != "*" and int(lo) > int(hi))): raise ValueError(f"bad multiplicity {s!r}")
        return s


class ClassDiagram(Strict):
    schemaVersion: Literal["1.2"]
    classes: List[Classifier]
    relations: List[ClRelation]
    constraints: List[Constraint]


class Sample(Strict):
    schemaVersion: Literal["1.2"]
    id: StrictStr
    domain: StrictStr
    size: Literal["small", "medium", "large"]
    language: Literal["en", "vi"]
    style: Literal["prose", "bullet list", "user stories"]
    requirements: StrictStr
    usecase: UseCaseDiagram
    class_: ClassDiagram = Field(alias="class")
    _v_id = field_validator("id")(_id("sample"))
    _v_domain = field_validator("domain")(_nonempty)
    _v_req = field_validator("requirements")(_nonempty)


def size_for(class_count: int) -> str:
    return "small" if class_count <= 7 else "medium" if class_count <= 14 else "large"
