"""The route table, and the glue that turns an `api` function into a DRF view with its OpenAPI description."""

from collections.abc import Callable
from typing import Literal, get_args, get_origin

from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.urls import path, re_path
from django.views.static import serve
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from pydantic import BaseModel, ValidationError
from pydantic.fields import FieldInfo
from rest_framework.decorators import api_view
from rest_framework.exceptions import APIException
from rest_framework.request import Request
from rest_framework.response import Response

from server import api, context, schema  # noqa: F401  (registers the request schema extension)
from server.settings import DIST
from server.wire import (
    CompareQuery,
    CompareReply,
    DraftReply,
    ErrorReply,
    FetchReply,
    FetchReq,
    FormReq,
    InvoiceReply,
    NbpReply,
    NbpReq,
    NumberQuery,
    NumberReq,
    OpenReply,
    PlanQuery,
    PlanReply,
    SaveReply,
    SendReply,
    SendReq,
    State,
    StateQuery,
)
from workspace import Workspace


def endpoint[Q: BaseModel, R: BaseModel](
    method: str, fn: Callable[[Workspace, Q], R | bytes], req: type[Q], reply: type[R] | type[bytes]
) -> Callable:
    """GET reads the request from the query string, other methods from the JSON body. Mistakes in the data or
    the request come back as 400 `{"error": …}`. A reply of `bytes` is a PDF."""
    query = method == "GET"
    pdf = reply is bytes
    params = [_param(n, f) for n, f in req.model_fields.items()] if query else []
    ok: dict = {(200, "application/pdf"): OpenApiTypes.BINARY} if pdf else {200: reply}

    @extend_schema(
        operation_id=fn.__name__,
        parameters=params,
        request=None if query else req,
        responses={**ok, 400: ErrorReply},
    )
    @api_view([method])
    def view(request: Request) -> HttpResponse:
        try:
            data = request.query_params.dict() if query else request.data
            result = fn(context.workspace(), req.model_validate(data))
        except ValidationError as e:
            first = e.errors()[0]
            return Response({"error": f"{'.'.join(map(str, first['loc']))}: {first['msg']}"}, status=400)
        except APIException as e:  # unreadable body, wrong content type
            return Response({"error": str(e.detail)}, status=e.status_code)
        except (ValueError, KeyError) as e:
            return Response({"error": str(e)}, status=400)
        if isinstance(result, bytes):
            return HttpResponse(result, content_type="application/pdf")
        return Response(result.model_dump(mode="json"))

    return view


def _param(name: str, field: FieldInfo) -> OpenApiParameter:
    """A query parameter typed like the request model's field: int, a Literal's choices, else a string."""
    kind = field.annotation
    value = getattr(kind, "__value__", None)  # `type X = Literal[...]`
    if value is not None:
        kind = value
    choices = get_args(kind) if get_origin(kind) is Literal else None
    return OpenApiParameter(name, int if kind is int else str, required=field.is_required(), enum=choices)


def index(_request: HttpRequest) -> FileResponse:
    if not (DIST / "index.html").exists():
        raise Http404("web/dist is missing: run `make build-web`, or use the Vite dev server")
    return FileResponse((DIST / "index.html").open("rb"))


urlpatterns = [
    path("api/state", endpoint("GET", api.state, StateQuery, State)),
    path("api/draft", endpoint("POST", api.draft, FormReq, DraftReply)),
    path("api/draft/pdf", endpoint("POST", api.draft_pdf, FormReq, bytes)),
    path("api/save", endpoint("POST", api.save, FormReq, SaveReply)),
    path("api/invoice", endpoint("GET", api.invoice, NumberQuery, InvoiceReply)),
    path("api/invoice/pdf", endpoint("GET", api.invoice_pdf, NumberQuery, bytes)),
    path("api/open", endpoint("POST", api.open_pdf, NumberReq, OpenReply)),
    path("api/plan", endpoint("GET", api.plan, PlanQuery, PlanReply)),
    path("api/send", endpoint("POST", api.send, SendReq, SendReply)),
    path("api/nbp", endpoint("POST", api.nbp, NbpReq, NbpReply)),
    path("api/fetch", endpoint("POST", api.fetch, FetchReq, FetchReply)),
    path("api/compare", endpoint("GET", api.compare, CompareQuery, CompareReply)),
    re_path(r"^assets/(?P<path>.*)$", serve, {"document_root": DIST / "assets"}),
    re_path(r"^(?P<path>favicon\.svg)$", serve, {"document_root": DIST}),
    path("", index),
]
