from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute


_PUBLIC_FIELDS = frozenset({
    "body", "file", "job_description", "resume_stats", "filename", "match_score",
    "resume_evidence", "id", "label", "text",
    "matching_keywords", "missing_keywords", "matched_skills", "missing_skills",
    "statistics", "sections", "category", "weight", "points_earned",
    "points_possible", "total_required_skills", "total_matched_skills",
    "total_missing_skills", "coverage_percentage", "total_points_earned",
    "total_points_possible", "section_name",
})
_PUBLIC_ERRORS = {
    "missing": "Field required",
    "json_invalid": "Invalid JSON",
    "string_type": "Expected a string",
    "list_type": "Expected a list",
    "dict_type": "Expected an object",
    "model_type": "Expected an object",
    "model_attributes_type": "Expected an object",
    "int_type": "Expected an integer",
    "int_parsing": "Expected an integer",
    "float_type": "Expected a number",
    "float_parsing": "Expected a number",
}


class PrivateInputRoute(APIRoute):
    """Report validation locations without echoing submitted resume data."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                detail = []
                for error in exc.errors():
                    code = error["type"]
                    # Custom errors can include input in the message, context, code,
                    # or a dynamic path segment. Emit only known fields and codes.
                    location = [
                        part if isinstance(part, int)
                        or (isinstance(part, str) and part in _PUBLIC_FIELDS)
                        else "<field>"
                        for part in error["loc"]
                    ]
                    detail.append({
                        "loc": location,
                        "type": code if code in _PUBLIC_ERRORS else "invalid_value",
                        "msg": _PUBLIC_ERRORS.get(code, "Invalid value"),
                    })
                return JSONResponse(status_code=422, content={"detail": detail})

        return handle
