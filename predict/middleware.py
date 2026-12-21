import logging


logger = logging.getLogger("predict.http")


class RequestSummaryMiddleware:
    """Log only server-defined route names and response status."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path_info.startswith("/api/"):
            match = getattr(request, "resolver_match", None)
            route = match.url_name if match else "unresolved"
            logger.info("api route=%s status=%d", route, response.status_code)
        return response
