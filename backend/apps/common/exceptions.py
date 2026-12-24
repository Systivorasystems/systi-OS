import uuid

from rest_framework.views import exception_handler

CODES = {
    400: "validation_error",
    401: "not_authenticated",
    403: "permission_denied",
    404: "not_found",
    429: "throttled",
}


def error_envelope(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return None
    data = response.data
    is_validation = response.status_code == 400
    message = "Please correct the fields." if is_validation else str(data.get("detail", "Error"))
    response.data = {
        "code": CODES.get(response.status_code, "error"),
        "message": message,
        "details": data if is_validation else {},
        "request_id": str(uuid.uuid4()),
    }
    return response
