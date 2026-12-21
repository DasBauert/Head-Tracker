"""Read/change the settings of both variants. The UI generates its form from
/schema (titles, groups, limits, apply live/restart/mixed, widget).

The routes are registered per variant with the matching model (instead of one
/api/{variant}/... route with an untyped dict) - that way DualSettings/
SingleSettings including CameraConfig appear completely in the OpenAPI schema
and the UI gets exact TypeScript types from it.
"""

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from pydantic import ValidationError

from ..state import SETTINGS_MODELS, Variant

router = APIRouter(tags=["settings"])


def _validation_error(exc: ValidationError) -> HTTPException:
    """422 with field path + message per error - the UI shows them at the field."""
    return HTTPException(422, exc.errors(include_url=False, include_context=False, include_input=False))


def _register(variant: Variant, model: type) -> None:
    prefix = f"/api/{variant.value}/settings"
    name = variant.value

    def store(request: Request):
        return request.app.state.ps3eye.stores[variant]

    @router.get(f"{prefix}/schema", operation_id=f"get_{name}_settings_schema")
    def get_schema() -> dict[str, Any]:
        return model.model_json_schema()

    @router.get(prefix, response_model=model, operation_id=f"get_{name}_settings")
    def get_settings(request: Request):
        return store(request).current

    @router.put(prefix, response_model=model, operation_id=f"replace_{name}_settings")
    def replace_settings(request: Request, data: dict[str, Any] = Body(...)):
        try:
            return store(request).replace(data)
        except ValidationError as exc:
            raise _validation_error(exc) from exc

    @router.patch(prefix, response_model=model, operation_id=f"update_{name}_settings")
    def update_settings(request: Request, changes: dict[str, Any] = Body(...)):
        """Only the given fields; nested fields (camera) are replaced completely -
        the UI sends the whole camera config."""
        try:
            return store(request).update(changes)
        except ValidationError as exc:
            raise _validation_error(exc) from exc

    @router.post(f"{prefix}/reset", response_model=model, operation_id=f"reset_{name}_settings")
    def reset_settings(request: Request):
        return store(request).reset()


for _variant, _model in SETTINGS_MODELS.items():
    _register(_variant, _model)
