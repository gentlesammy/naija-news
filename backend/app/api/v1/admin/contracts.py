"""Common documentation/permission declaration, validated again at factory completion."""

from collections.abc import Callable
from typing import Any

from flask import g
from flask_smorest import Blueprint

from app.schemas.cache import NO_STORE_HEADERS, RETRY_PROBLEM_HEADERS
from app.schemas.common import ProblemSchema
from app.services import admin_security as security
from app.services.admin_accounts import Transition


def operation(blp: Blueprint, permission: str, schema: Any) -> Callable[..., Any]:
    def decorate(function: Callable[..., Any]) -> Any:
        function = security.requires(permission)(function)
        if permission in security.STEP_UP:
            function = security.requires_step_up(function)
        function = blp.doc(
            security=[
                (
                    {"AdminPreauth": [], "AdminCsrf": []}
                    if permission in security.PREAUTH
                    else {
                        "AdminSession": [],
                        **({"AdminCsrf": []} if permission in security.MUTATIONS else {}),
                    }
                )
            ],
            **{"x-permission": permission, "x-step-up": permission in security.STEP_UP},
        )(function)
        for status in (400, 401, 403, 409, 413, 415, 429, 503):
            function = blp.alt_response(
                status,
                schema=ProblemSchema,
                content_type="application/problem+json",
                headers=RETRY_PROBLEM_HEADERS if status in {429, 503} else NO_STORE_HEADERS,
            )(function)
        return blp.response(200, schema, headers=NO_STORE_HEADERS)(function)

    return decorate


def result(transition: Transition) -> dict[str, Any]:
    g.admin_new_preauth = transition.preauth
    g.admin_new_session = transition.session
    g.admin_clear_cookies = transition.clear
    return {"data": transition.data, "meta": {}}
