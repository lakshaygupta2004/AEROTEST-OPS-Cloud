"""Translate known request decoding/validation failures at the HTTP boundary."""
import json

from flask import request
from pydantic import ValidationError

from .db import Problem, require


class RequestFields(dict):
    def __missing__(self, key):
        raise Problem('Missing required request field')


def object_fields():
    data = request.get_json() if request.is_json else {}
    require(isinstance(data, dict), 'Expected a JSON object')
    return RequestFields(data)


def string_field(fields, name):
    value = fields.get(name)
    require(isinstance(value, str), 'Expected a text field')
    return value


def integer(value):
    require(type(value) in (int, str), 'Expected an integer')
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        raise Problem('Expected an integer') from None


def json_field(fields, name):
    try:
        return json.loads(string_field(fields, name))
    except json.JSONDecodeError:
        raise Problem('Invalid JSON text in request field') from None


def validated(model, data, **options):
    try:
        return model.model_validate(data, **options)
    except ValidationError:
        raise Problem('Invalid input. Check fields, types and format.') from None
