from contextlib import asynccontextmanager
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime
from io import BytesIO
import json
import secrets
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID, uuid4

import psycopg
from fastapi import Header, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool
from psycopg import Connection
from psycopg_pool import PoolTimeout
from psycopg.types.json import Jsonb
from backend.services.component_formats import native_preview_kind

from .dashboard_visibility import visibility_ctes
from . import converted_previews, physical_spaces, space_setup, site_transfer
from .operation_policy import operation_policy
from .component_pages import component_summary, previewable_component_page
from .audit_context import (
    decode_change_reason,
    actor_email_context,
    actor_name_context,
    actor_user_id_context,
    actor_type_context,
    change_reason_context,
    correlation_id_context,
    event_source_context,
    request_id_context,
)
from .authentication import CSRF_COOKIE, SESSION_COOKIE, Principal, hash_secret, principal_from_request, resolve_principal, router as authentication_router
from .service_authentication import (
    TEXT_INDEXING_ROUTE_PREFIX, resolve_text_indexer_principal, service_request_allowed,
)
from .crud import create_row, delete_row, get_or_404, list_rows, update_row
from .concurrency import expected_version
from .continuity_lock import acquire_continuity_shared_lock
from .content_storage import GovernedUpload, configured_storage, inspect_upload, stage_governed_upload
from .database import close_pool, get_connection, get_consistent_connection, open_pool, pool
from .document_conversion import ConversionUnavailable, UnsupportedPreview, pdf_rendition
from .number_suggestions import next_numbers, router as number_suggestions_router
from .creation_roles import creation_role_options as _creation_role_options, has_creator_role_in_unit, select_creator_role as _select_creator_role
from . import creation_requests
from .creation_requests import CreationKey,DirectSubmission,CompletedCreation
from .code_generation import CodeGenerationError, is_blank_text
from .code_generation_creation import CreationBatch, generation_context, normalize_create_text, persist_batch
from .code_generator_routes import generator_error
from .code_generation_access import router as code_generation_access_router
from .entity_localization import localized_projection, preferred_language
from .schemas import (
    NonBlankString,
    AggregationCreate,
    AggregationRead,
    AggregationDetailRead,
    AggregationUpdate,
    DigitalComponentCreate,
    DigitalComponentRead,
    DigitalComponentUpdate,
    ComponentReorderRequest,
    ComponentMoveRequest,
    EventHistoryRead,
    RecordCreate,
    RecordDraftComponentRead,
    RecordDraftCreate,
    RecordDraftRead,
    RecordDraftUpdate,
    RecordRead,
    RecordPlacementCorrection,
    VitalStatusChange,
    ReviewDateChange,
    AggregationLocationChange,
    AggregationLocationPreview,
    AggregationLocationPreviewRead,
    RecordUpdate,
    SearchRequest,
    GlobalSearchRequest,
    SearchResponse,
    ResourceCapabilitiesRead,
    OwnershipDashboardCount,
    CreationRoleOption,
)
from .search import global_search_rows, search_rows
from .security_level_events import append_security_level_event, validate_security_level_change
from .resource_authorization import (
    audit_governance_view_if_used, lock_visible_resource, operation_allowed, require_clearance_for_level,
    require_closed_placement_correction, require_component_operation,
    require_destination_record_permission, require_draft_owner, require_global,
    require_resource_operation,
)
from .user_management import router as user_management_router
from .worker_badges import router as worker_badges_router
from .classification_management import router as classification_management_router
from .scheme_transfer.routes import router as scheme_transfer_router
from .browse import router as browse_router
from .favourites import router as favourites_router
from . import typed_metadata
from .schemas import TypeAssignment
from .metadata_json import JsonSource, preserve_search_numbers
from .resource_types import router as resource_types_router
from .resource_relationships import router as resource_relationships_router
from .disposition.routes import router as disposition_router
from .application_settings_routes import router as application_settings_router
from .code_generator_routes import router as code_generators_router
from .application_configuration import router as application_configuration_router
from .application_settings import cache as settings_cache
from .security_levels import router as security_levels_router
from .authorization_admin import router as authorization_admin_router
from .resource_acls import router as resource_acl_router
from .governance_authorization import router as governance_authorization_router
from .security_operations import router as security_operations_router
from .dashboard import router as dashboard_router
from .holds import router as holds_router
from .text_indexing import router as text_indexing_router
from .reindexing import router as reindexing_router
from .saved_searches import router as saved_searches_router
from .messaging.routes import router as messaging_router
from .messaging import capture as messaging_capture
from .localization import (
    localization_readiness, router as localization_router,
    synchronize_message_definitions,
)
from .entity_translations import router as entity_translations_router
from .authorization_policy import load_policy_context, require_audit_view


RESOURCE_MEDIA = {"digital", "physical", "mixed"}



def _medium_error(code: str, message: str, **details) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": code, "message": message, **details})


def _record_medium_allowed(parent_medium: str, record_medium: str) -> bool:
    return parent_medium == "mixed" or parent_medium == record_medium


def _resolved_record_medium(parent: dict, requested: str | None) -> str:
    medium = requested or parent["medium"]
    if not _record_medium_allowed(parent["medium"], medium):
        raise _medium_error(
            "record_medium_not_allowed_by_parent",
            f"A {parent['medium']} aggregation can only contain compatible records.",
            parent_medium=parent["medium"], requested_medium=medium,
        )
    return medium


def _require_record_accepts_components(connection: Connection, record_id: int) -> dict:
    record = connection.execute(
        "SELECT id,medium FROM records WHERE id=%s FOR KEY SHARE", (record_id,),
    ).fetchone()
    if record is not None and record["medium"] == "physical":
        raise HTTPException(status_code=409, detail={
            "code": "physical_record_disallows_digital_components",
            "message": "This is a physical record. Digital files cannot be added.",
        })
    return record


def _require_draft_accepts_components(draft: dict) -> None:
    if draft.get("medium") == "physical":
        raise HTTPException(status_code=409, detail={
            "code": "physical_record_disallows_digital_components",
            "message": "This draft is for a physical record. Digital files cannot be added.",
        })
    if not draft.get("medium"):
        raise HTTPException(status_code=409, detail={
            "code": "record_medium_required_before_components",
            "message": "Select the parent aggregation and record medium before adding digital files.",
        })


from .messaging.realtime import Gateway, router as messaging_realtime_router
from .messaging.notification_routes import router as notification_administration_router
from .messaging.notification_registry import initialize_registry
from .messaging.notification_configuration import readiness as notification_readiness


@asynccontextmanager
async def lifespan(application: FastAPI):
    open_pool()
    # Load database configuration before business consumers or background work.
    settings_cache.invalidate()
    try:
        with pool.connection() as connection:
            settings_cache.for_connection(connection)  # Fail on missing/invalid rows.
            from .processing_copies import recover_renditions
            recover_renditions()
            from .application_settings_migration import readiness
            if not readiness(connection)["ready"]:
                raise RuntimeError("application_settings_migration_incomplete; run the reviewed preview/apply command")
    except Exception:
        close_pool()
        raise
    synchronize_message_definitions()
    initialize_registry()
    with pool.connection() as connection:
        notification_readiness(connection)
    application.state.messaging_gateway = Gateway()
    application.state.messaging_gateway.start()
    from .messaging.operations import Worker
    application.state.messaging_worker = Worker(application.state.messaging_gateway)
    application.state.messaging_worker.start()
    from .space_wizard_work import WizardWorker
    application.state.wizard_worker = WizardWorker()
    application.state.wizard_worker.start()
    try:
        yield
    finally:
        await application.state.wizard_worker.stop()
        await application.state.messaging_worker.stop()
        await application.state.messaging_gateway.stop()
        close_pool()


app = FastAPI(
    title="ERMS API",
    version="0.1.0",
    description="REST API for the Electronic Records Management System.",
    lifespan=lifespan,
)


# Match this fixed path before FastAPI builds the other router contexts.
@app.post("/api/v1/full-text-search", response_model=None, tags=["search"])
@operation_policy("resource_scoped", "record.view", "record.view")
def full_text_search(
    payload: GlobalSearchRequest,
    principal: Principal = Depends(principal_from_request),
    connection: Connection = Depends(get_connection, scope="function"),
):
    return global_search_rows(connection, payload, session_id=principal.session_id, user_id=principal.user_id)


app.include_router(converted_previews.router)
from . import physical_bulk, physical_bulk_options, physical_packing, physical_placement, physical_runs, physical_scan_labels, physical_scanning
from . import physical_finder
app.include_router(physical_finder.router)
app.include_router(physical_placement.router)
from . import physical_requests, physical_loans, physical_loan_scans, physical_request_groups
app.include_router(physical_loans.router)
app.include_router(physical_loan_scans.router)
app.include_router(physical_requests.router)
app.include_router(physical_request_groups.router)
app.include_router(physical_scanning.router)
app.include_router(physical_scan_labels.router)
from . import physical_moves
app.include_router(physical_bulk.router)
app.include_router(physical_moves.router)
app.include_router(physical_bulk_options.router)
app.include_router(physical_packing.router)
app.include_router(physical_runs.router)
app.include_router(physical_spaces.router)
app.include_router(space_setup.router)
app.include_router(site_transfer.router)
app.include_router(messaging_realtime_router)
app.include_router(notification_administration_router)
app.include_router(number_suggestions_router)
app.include_router(user_management_router)
app.include_router(worker_badges_router)
app.include_router(authentication_router)
app.include_router(scheme_transfer_router)
app.include_router(classification_management_router)
app.include_router(browse_router)
app.include_router(favourites_router)
app.include_router(resource_types_router)
app.include_router(resource_relationships_router)
app.include_router(disposition_router)
app.include_router(application_settings_router)
app.include_router(code_generators_router)
app.include_router(code_generation_access_router)
app.include_router(application_configuration_router)
app.include_router(security_levels_router)
app.include_router(authorization_admin_router)
app.include_router(resource_acl_router)
app.include_router(governance_authorization_router)
app.include_router(security_operations_router)
app.include_router(dashboard_router)
app.include_router(holds_router)
app.include_router(text_indexing_router)
app.include_router(reindexing_router)
app.include_router(saved_searches_router)
from .messaging.monitor import router as messaging_monitor_router
app.include_router(messaging_monitor_router)
app.include_router(messaging_router)
app.include_router(localization_router)
app.include_router(entity_translations_router)


# Pydantic's default validation response includes the rejected input, including
# nested write-only credentials. Explicit settings/generator models return their
# translated validation feedback without echoing rejected input.
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, error: RequestValidationError):
    if request.url.path.startswith("/api/v1/code-generators"):
        return JSONResponse(status_code=422,content={"detail":{
            "code":"code_generator_invalid","message_key":"code_generation.error.invalid","parameters":{},
        }})
    if request.url.path.startswith("/api/v1/application-settings"):
        return JSONResponse(status_code=422, content={"detail": {
            "code": "application_settings_invalid_update",
            "message_key": "settings.error.invalid_update", "parameters": {},
        }})
    return await request_validation_exception_handler(request, error)


@app.exception_handler(CodeGenerationError)
async def code_generation_error_handler(_, error: CodeGenerationError):
    translated=generator_error(error)
    return JSONResponse(status_code=translated.status_code,content={"detail":translated.detail})


@app.exception_handler(CompletedCreation)
async def completed_creation_handler(_,error:CompletedCreation):
    model=RecordRead if error.kind=="record" else AggregationRead
    return JSONResponse(status_code=201,content=model.model_validate(error.response).model_dump(mode="json"))


EVENT_SOURCES = {
    "api", "web_ui", "bulk_import", "background_worker", "scheduled_job",
    "integration", "migration", "seeding", "administrative_tool", "cli", "oidc_sync",
    "directory_sync",
}


def _request_uuid(value: str | None, header_name: str) -> str:
    if value is None:
        return str(uuid4())
    try:
        return str(UUID(value))
    except ValueError as exception:
        raise ValueError(f"{header_name} must be a valid UUID") from exception


from .messaging.operations import request_metrics
app.middleware("http")(request_metrics)


@app.middleware("http")
async def audit_request_context(request: Request, call_next):
    try:
        request_id = _request_uuid(request.headers.get("X-Request-ID"), "X-Request-ID")
        correlation_header = request.headers.get("X-Correlation-ID")
        correlation_id = (
            _request_uuid(correlation_header, "X-Correlation-ID")
            if correlation_header
            else request_id
        )
    except ValueError as exception:
        return JSONResponse(status_code=400, content={"detail": str(exception)})

    change_reason = decode_change_reason(request.headers.get("X-Change-Reason", ""))
    if len(change_reason) > 2000:
        return JSONResponse(
            status_code=400,
            content={"detail": "X-Change-Reason cannot exceed 2000 characters"},
        )

    event_source = request.headers.get("X-Event-Source", "api").strip().lower()
    if event_source not in EVENT_SOURCES:
        return JSONResponse(
            status_code=400,
            content={"detail": "X-Event-Source is not an approved event source"},
        )

    request_token = request_id_context.set(request_id)
    correlation_token = correlation_id_context.set(correlation_id)
    principal = None
    service_principal = None
    cookie_token = request.cookies.get(SESSION_COOKIE)
    authorization = request.headers.get("authorization", "")
    bearer_token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else None
    internal_text_indexing_path = request.url.path.startswith(TEXT_INDEXING_ROUTE_PREFIX)
    service_key_present = bool(bearer_token and bearer_token.startswith("wti_"))
    if service_key_present and not internal_text_indexing_path:
        return JSONResponse(status_code=401, content={"detail": "invalid authentication credentials"})
    session_token = None if internal_text_indexing_path else (bearer_token or cookie_token)
    request_settings = None
    if internal_text_indexing_path or session_token:
        try:
            def authenticate():
                # A search-cache INSERT takes a foreign-key KEY SHARE lock on its
                # login_sessions row until the search transaction commits. A
                # simultaneous request used to authenticate with FOR UPDATE here
                # on the event-loop thread. Waiting for that row could freeze the
                # loop, preventing the first request's dependency cleanup/commit
                # from releasing it: a database/application wait cycle which
                # PostgreSQL alone cannot identify as a database deadlock.
                #
                # resolve_principal now uses a compatible NO KEY UPDATE lock,
                # but revocation/expiry writes and pool exhaustion can still
                # legitimately wait. Run the WHOLE synchronous transaction in a
                # worker, including policy/settings reads and connection exit.
                # The loop remains free to finish requests and their cleanup.
                # Do not move just the SELECT to a worker or return its connection
                # to the event loop. Set request state only after commit below.
                principal = service_principal = policy_context = request_settings = None
                with pool.connection() as authentication_connection:
                    if internal_text_indexing_path and bearer_token:
                        service_principal = resolve_text_indexer_principal(
                            authentication_connection, bearer_token,
                            worker_id=request.headers.get("X-Worker-ID"),
                        )
                    elif session_token:
                        principal = resolve_principal(
                            authentication_connection, session_token,
                            activity=request.url.path.rstrip("/") != converted_previews.RENEW_PATH,
                        )
                        policy_context = (
                            load_policy_context(authentication_connection, principal)
                            if principal else None
                        )
                    if service_principal or principal:
                        request_settings = settings_cache.for_connection(authentication_connection)
                return principal, service_principal, policy_context, request_settings

            principal, service_principal, policy_context, request_settings = await run_in_threadpool(authenticate)
            request.state.policy_context = policy_context
        except PoolTimeout:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"detail": "database connection pool is busy; retry shortly"},
                headers={"Retry-After": "1", "X-Request-ID": request_id,
                         "X-Correlation-ID": correlation_id},
            )
    public_path = (
        request.url.path == "/health"
        or request.url.path == "/api/v1/auth/login"
        or request.url.path in {"/docs", "/openapi.json", "/redoc"}
    )
    authenticated = service_principal if internal_text_indexing_path else principal
    if request.url.path.startswith("/api/v1/") and not public_path and authenticated is None:
        return JSONResponse(status_code=401, content={"detail": "authentication required"})
    if service_principal and not service_request_allowed(
        service_principal.credential_id,
        request_settings["TEXT_INDEXER_RATE_LIMIT_PER_MINUTE"],
    ):
        return JSONResponse(status_code=429, content={"detail": "request rate limit exceeded"},
                            headers={"Retry-After": "1"})
    if principal and request.method == "POST":
        is_reindex = request.url.path.endswith("/reindex")
        is_search = request.url.path.endswith(("/search", "/advanced-search")) or request.url.path == "/api/v1/full-text-search"
        if is_reindex and not service_request_allowed(
            -1_000_000_000-principal.user_id,
            request_settings["MANUAL_REINDEX_RATE_LIMIT_PER_MINUTE"],
        ):
            return JSONResponse(status_code=429,content={"detail":{"code":"reindex_rate_limit_exceeded"}},
                                headers={"Retry-After":"60"})
        if is_search and not service_request_allowed(
            -principal.user_id,
            request_settings["SEARCH_RATE_LIMIT_PER_MINUTE"],
        ):
            return JSONResponse(status_code=429,content={"detail":{"code":"search_rate_limit_exceeded"}},
                                headers={"Retry-After":"1"})
    if principal and principal.must_change_password and request.url.path not in {
        "/api/v1/auth/me", "/api/v1/auth/change-password", "/api/v1/auth/logout"
    }:
        return JSONResponse(status_code=403, content={"detail": "password change required"})
    if principal and cookie_token and not bearer_token and request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf = request.headers.get("x-csrf-token", "")
        if not csrf or not secrets.compare_digest(hash_secret(csrf), hash_secret(request.cookies.get(CSRF_COOKIE, ""))):
            return JSONResponse(status_code=403, content={"detail": "CSRF validation failed"})
    request.state.principal = principal
    request.state.service_principal = service_principal
    if not hasattr(request.state, "policy_context"):
        request.state.policy_context = None
    actor = principal or service_principal
    actor_token = actor_type_context.set(
        "automated_process" if service_principal else ("user" if principal else "anonymous")
    )
    actor_user_token = actor_user_id_context.set(str(actor.user_id) if actor else "")
    actor_name_token = actor_name_context.set(actor.name if actor else "")
    actor_email_token = actor_email_context.set(principal.email if principal else "")
    source_token = event_source_context.set(event_source)
    reason_token = change_reason_context.set(change_reason)
    try:
        response = await call_next(request)
        if (response.status_code>=400 and getattr(request.state,"creation_no_completed_result",False)
                and not getattr(request.state,"creation_finished",False)):
            # The per-submission lock found no earlier completion and this
            # attempt never finished its transaction. Preserve ordinary error
            # bodies while allowing clients to distinguish a confirmed failure.
            response.headers["Creation-Outcome"]="not-created"
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Correlation-ID"] = correlation_id
        return response
    finally:
        change_reason_context.reset(reason_token)
        event_source_context.reset(source_token)
        actor_email_context.reset(actor_email_token)
        actor_name_context.reset(actor_name_token)
        actor_user_id_context.reset(actor_user_token)
        actor_type_context.reset(actor_token)
        correlation_id_context.reset(correlation_token)
        request_id_context.reset(request_token)


@app.exception_handler(psycopg.Error)
async def database_error_handler(_, exception: psycopg.Error):
    sqlstate = exception.sqlstate
    constraint_messages = {
        "aggregation_medium_active_loan": (
            "aggregation_medium_active_loan",
            "Complete the loan return before changing the medium to Digital.",
        ),
        "aggregation_medium_storage_assigned": (
            "aggregation_medium_storage_assigned",
            "Clear the physical location and box assignments before changing the medium to Digital.",
        ),
        "aggregation_medium_contents_conflict": (
            "aggregation_medium_contents_conflict",
            "The selected medium conflicts with contained aggregations, records or drafts.",
        ),
        "aggregation_medium_mismatch": (
            "aggregation_medium_mismatch",
            "A child aggregation must have the same medium as its parent.",
        ),
        "record_medium_not_allowed_by_parent": (
            "record_medium_not_allowed_by_parent",
            "The record's medium is incompatible with its parent aggregation.",
        ),
        "aggregations_dates_in_order": (
            "aggregation_dates_out_of_order",
            "The aggregation's closing date cannot be earlier than its opening date.",
        ),
        "org_units_dates_in_order": (
            "organization_unit_dates_out_of_order",
            "The organization unit's deactivation date cannot be earlier than its creation date.",
        ),
        "users_dates_in_order": (
            "user_dates_out_of_order",
            "The account's deactivation date cannot be earlier than its creation date.",
        ),
        "roles_dates_in_order": (
            "role_dates_out_of_order",
            "The role's deactivation date cannot be earlier than its creation date.",
        ),
        "user_role_assignments_dates_in_order": (
            "assignment_dates_out_of_order",
            "The assignment's end date cannot be earlier than its start date.",
        ),
        "classification_schemes_dates_in_order": (
            "classification_scheme_dates_out_of_order",
            "The classification scheme's dates are not in a valid chronological order.",
        ),
        "classifications_dates_in_order": (
            "classification_dates_out_of_order",
            "The classification's deactivation date cannot be earlier than its creation date.",
        ),
    }
    constraint_name = exception.diag.constraint_name
    if constraint_name == "physical_loan_digital_aggregation":
        return JSONResponse(status_code=409, content={"detail": {"code": "request_item_unavailable"}})
    primary = exception.diag.message_primary or "database constraint violated"
    if primary in {"code_generator_field_protected", "code_generator_field_code_protected"}:
        message = ({"message_key": "code_generation.error.field_code_protected"}
                   if primary == "code_generator_field_code_protected" else
                   {"message_key": "code_generation.error.field_protected"})
        return JSONResponse(status_code=409, content={"detail": {
            "code": primary, **message, "parameters": json.loads(exception.diag.message_detail),
        }})
    hold_failure_codes = {
        "effective_hold_prevents_deletion", "effective_hold_prevents_component_addition",
        "effective_hold_prevents_component_deletion", "effective_hold_prevents_component_reordering",
        "effective_hold_prevents_component_replacement", "effective_hold_prevents_metadata_change",
        "hold_not_empty", "hold_held_item_management_required_for_held_move",
    }
    if primary in hold_failure_codes:
        # The failed write transaction is rolled back, so record the rejected
        # operation in an independent transaction instead of losing the audit.
        try:
            with pool.connection() as audit_connection:
                audit_connection.execute(
                    """SELECT set_config('app.user_id',%s,true),set_config('app.actor_name',%s,true),
                              set_config('app.actor_email',%s,true),set_config('app.actor_type',%s,true),
                              set_config('app.event_source',%s,true),set_config('app.request_id',%s,true),
                              set_config('app.correlation_id',%s,true),set_config('app.change_reason',%s,true)""",
                    (actor_user_id_context.get(),actor_name_context.get(),actor_email_context.get(),actor_type_context.get(),
                     event_source_context.get(),request_id_context.get(),correlation_id_context.get(),change_reason_context.get()),
                )
                audit_connection.execute(
                    "SELECT append_domain_event('hold_operation',0,'HOLD_OPERATION_BLOCKED',%s::jsonb)",
                    (json.dumps({"failure_code": primary}),),
                )
        except psycopg.Error:
            pass
    if sqlstate == "42501" and primary == "insufficient_type_access":
        return JSONResponse(status_code=403,content={"detail":{"code":primary}})
    if primary.startswith("disposition_") and primary.replace("_", "").isalnum():
        return JSONResponse(status_code=403 if sqlstate=="42501" else 409,
                            content={"detail": {"code": primary}})
    if sqlstate == "23505" and constraint_name in {
        "aggregations_aggregation_number_key", "records_record_number_key",
    }:
        return JSONResponse(status_code=409, content={"detail": {
            "code": "duplicate_resource_number",
            "resource": "aggregations" if constraint_name.startswith("aggregations_") else "records",
        }})
    if constraint_name == "resource_field_unique_scope":
        return JSONResponse(status_code=422, content={"detail": {
            "code": "unique_scope", "message_key": "resource_types.ui.unique_scope"}})
    if constraint_name == "resource_field_unique_default":
        return JSONResponse(status_code=422, content={"detail": {
            "code": "unique_default", "message_key": "resource_types.ui.unique_default"}})
    if constraint_name in {"record_type_value_taken", "aggregation_type_value_taken"}:
        return JSONResponse(status_code=409, content={"detail": {
            "code": "unique_existing", "message_key": "resource_types.ui.unique_existing"}})
    if constraint_name == "resource_field_code_unique":
        return JSONResponse(status_code=409, content={"detail": {"code": "resource_field_code_taken"}})
    if constraint_name in {"space_root_code","space_sibling_code"}:
        return JSONResponse(status_code=409, content={"detail":{
            "message_key":"spaces.ui.duplicate_code","field":"code"}})
    if primary in {"The parent security ceiling is lower","A child exceeds the new security ceiling"}:
        return JSONResponse(status_code=422, content={"detail":{
            "message_key":"spaces.ui.ceiling_conflict","field":"security_level_id"}})
    if primary == "The security order conflicts with a space ceiling":
        return JSONResponse(status_code=422, content={"detail":{
            "message_key":"spaces.ui.ceiling_conflict","field":"level_number"}})
    if primary == "Publication requires an active terminal space":
        return JSONResponse(status_code=422, content={"detail":{
            "message_key":"spaces.ui.publication_requires_terminal"}})
    if primary == "Invalid Site or incompatible box usage":
        return JSONResponse(status_code=422, content={"detail":{
            "message_key":"spaces.ui.slots_require_boxes","field":"box_usage"}})
    if constraint_name == "resource_field_code_format":
        return JSONResponse(status_code=422, content={"detail": {"code": "resource_field_code_invalid"}})
    friendly_constraint = constraint_messages.get(constraint_name or "")
    if isinstance(exception, PoolTimeout):
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        detail = "database connection pool is busy; retry shortly"
    elif sqlstate in {"23001", "23503", "23505", "P0001"}:
        status_code = status.HTTP_409_CONFLICT
        detail = (
            {
                "code": "security_hierarchy_violation",
                "message": "The security level conflicts with the containing aggregation",
                "context": exception.diag.message_detail,
            }
            if primary == "security_hierarchy_violation"
            else primary
        )
    elif friendly_constraint:
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        code, message = friendly_constraint
        detail = {
            "code": code,
            "message": message,
            "technical_detail": exception.diag.message_primary
            or f"database constraint {constraint_name} was violated",
            "constraint": constraint_name,
        }
    elif isinstance(exception, (psycopg.IntegrityError, psycopg.DataError)):
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        detail = exception.diag.message_primary or "database constraint violated"
    else:
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        detail = "database operation failed"
    return JSONResponse(
        status_code=status_code,
        content={"detail": detail},
    )


@app.get("/health", tags=["system"])
@operation_policy("public")
def health(connection: Connection = Depends(get_connection, scope="function")) -> dict[str, Any]:
    connection.execute("SELECT 1")
    settings = settings_cache.for_connection(connection)
    notifications = notification_readiness(connection)
    if not notifications["ready"]:
        raise HTTPException(status_code=503, detail={"code": "notification_readiness_failed", "notifications": notifications})
    return {
        "status": "ok",
        "notifications": notifications,
        "messaging_realtime": app.state.messaging_gateway.health(),
        "full_text_search_enabled": settings["FULL_TEXT_SEARCH_ENABLED"],
        "content_indexing_scheduling_enabled": settings["CONTENT_INDEXING_SCHEDULING_ENABLED"],
        "localization": localization_readiness(connection),
    }






@app.get(
    "/api/v1/creation-role-options",
    response_model=list[CreationRoleOption], tags=["authorization"],
)
@operation_policy("authenticated_only")
def creation_role_options(
    request: Request,
    parent_aggregation_id: int | None = None,
    connection: Connection = Depends(get_connection, scope="function"),
):
    return _creation_role_options(
        connection, parent_aggregation_id,
        language_tag=preferred_language(connection, request),
    )


@app.get(
    "/api/v1/dashboard/ownership-counts",
    response_model=list[OwnershipDashboardCount],
    tags=["dashboard"],
)
@operation_policy("authenticated_only")
def dashboard_ownership_counts(
    request: Request,
    connection: Connection = Depends(get_connection, scope="function"),
):
    rows = list(connection.execute(
        f"""WITH RECURSIVE {visibility_ctes(ordinary_access=True)}, eligible_units AS (
                SELECT DISTINCT u.id,u.code,u.name,u.translations FROM assigned_roles a JOIN org_units u ON u.id=a.org_unit_id
           )
           SELECT unit.id AS org_unit_id,unit.code AS org_unit_code,
                  unit.name AS org_unit_name,unit.translations,
                  (SELECT count(*) FROM authorized_aggregations a WHERE a.owning_org_unit_id=unit.id) AS aggregation_count,
                  (SELECT count(*) FROM authorized_records r WHERE r.owning_org_unit_id=unit.id) AS record_count
           FROM eligible_units unit
           ORDER BY unit.name COLLATE "C",unit.id"""
    ).fetchall())
    language_tag = preferred_language(connection, request)
    for row in rows:
        row["name"] = row["org_unit_name"]
        row["org_unit_name"] = localized_projection(row, language_tag, "name")["name"]
        row.pop("name", None)
        row.pop("translations", None)
    return sorted(rows, key=lambda row: (
        str(row["org_unit_name"] or "").casefold(), row["org_unit_id"]
    ))


@app.post(
    "/api/v1/aggregations",
    response_model=AggregationRead,
    status_code=status.HTTP_201_CREATED,
    tags=["aggregations"],
)
@operation_policy("resource_scoped", "aggregation.create_root",
                  conditional_resource_authorization={"type_access": {"type_id": "Use selected aggregation type", "parent_aggregation_id": "Use parent type for aggregation.add_child"}})
def create_aggregation(
    payload: AggregationCreate, raw: JsonSource, submission_key: DirectSubmission,request:Request,
    connection: Connection = Depends(get_connection, scope="function"),
):
    acquire_continuity_shared_lock(connection)
    require_global(connection,"aggregation.create_root" if payload.parent_aggregation_id is None else "aggregation.create_child")
    submission=creation_requests.begin(connection,submission_key,"aggregation.create",raw)
    earlier=creation_requests.replay(connection,submission)
    if earlier is not None:
        return earlier
    values = payload.model_dump(exclude={"creator_acl_role_id","field_values","generation_intent","location_reason"})
    if payload.location_reason:
        connection.execute("SELECT set_config('app.placement_reason',%s,true)",(payload.location_reason,))
    if any(values.get(k) is not None for k in physical_placement.FIELDS):
        require_global(connection,"aggregation.location.change")
        for side in ("current","assigned"):
            member=values.get(side+"_box_id")
            if member is not None:
                destination = physical_placement.box_destination(connection, member, side)
                if values.get(side+"_space_id") is not None and values[side+"_space_id"]!=destination:
                    raise HTTPException(422,detail="Select a box at the specified location")
                values[side+"_space_id"]=destination
    selected_role = _select_creator_role(
        connection, payload.creator_acl_role_id, payload.parent_aggregation_id,
    )
    if payload.parent_aggregation_id is None:
        values["medium"] = payload.medium or settings_cache.for_connection(connection)["DEFAULT_ROOT_AGGREGATION_MEDIUM"]
        level_id = payload.security_level_id or connection.execute(
            "SELECT lowest_security_level_id() AS id"
        ).fetchone()["id"]
        require_global(connection, "aggregation.create_root")
        require_clearance_for_level(connection, level_id)
        values["owning_org_unit_id"] = selected_role["org_unit_id"]
    else:
        parent = require_resource_operation(
            connection, "aggregation", payload.parent_aggregation_id,
            "aggregation.create_child", "aggregation.add_child",
        )
        if payload.medium is not None and payload.medium != parent["medium"]:
            raise _medium_error(
                "aggregation_medium_mismatch",
                "A child aggregation must use the same medium as its parent.",
                parent_medium=parent["medium"], requested_medium=payload.medium,
            )
        values["medium"] = parent["medium"]
        level_id = payload.security_level_id or parent["security_level_id"]
        require_clearance_for_level(connection, level_id)
    connection.execute(
        "SELECT set_config('app.creator_acl_role_id',%s,true),set_config('app.event_metadata',%s,true)",
        (str(selected_role["role_id"]), json.dumps({
            "creator_acl_role_id": selected_role["role_id"],
            "creator_acl_role_code": selected_role["role_code"],
            "creator_org_unit_id": selected_role["org_unit_id"],
        })),
    )
    row=_create_generated_resource(connection,"aggregation",payload,raw,selected_role,level_id,values)
    if any(values.get(k) is not None for k in physical_placement.FIELDS):
        effective=connection.execute("SELECT current_id AS current,assigned_id AS assigned FROM physical_location_ids(%s)",(row["id"],)).fetchone()
        connection.execute("SELECT append_domain_event('aggregation',%s,'RESOURCE_LOCATION_CHANGED',%s,NULL)",
            (row["id"],Jsonb({"old":{},"new":physical_placement.location_snapshot(connection,values,effective),
                              "movement_reason":payload.location_reason,"authorization_basis":"creation"})))
    creation_requests.complete(connection,submission,"aggregation",[row],row)
    creation_requests.finished(request)
    return row


@app.get("/api/v1/aggregations", response_model=list[AggregationRead], tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.view", "aggregation.view")
def list_aggregations(
    parent_aggregation_id: int | None = None,
    owning_org_unit_id: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    connection: Connection = Depends(get_connection, scope="function"),
):
    if parent_aggregation_id is not None and connection.execute(
        "SELECT 1 FROM aggregations WHERE id=%s AND current_user_can_view_aggregation(id)",
        (parent_aggregation_id,),
    ).fetchone() is None:
        return []
    return list_rows(
        connection,
        "aggregations",
        limit=limit,
        offset=offset,
        filters={"parent_aggregation_id": parent_aggregation_id,
                 "owning_org_unit_id": owning_org_unit_id},
    )


async def structured_search_payload(payload: SearchRequest, request: Request):
    await preserve_search_numbers(request, payload)
    return payload


@app.post(
    "/api/v1/aggregations/search",
    response_model=None,
    tags=["aggregations"],
)
@operation_policy("resource_scoped", "aggregation.view", "aggregation.view")
def search_aggregations(
    payload: Annotated[SearchRequest, Depends(structured_search_payload)],
    record_creation: bool = False,
    digital_only: bool = False,
    display_filter: str | None = None,
    principal: Principal = Depends(principal_from_request),
    connection: Connection = Depends(get_connection, scope="function"),
):
    return search_rows(connection, "aggregations", payload, session_id=principal.session_id, user_id=principal.user_id, endpoint="/api/v1/aggregations/search", record_creation=record_creation, digital_only=digital_only, display_filter=display_filter)


@app.post("/api/v1/aggregations/advanced-search", response_model=None, tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.view", "aggregation.view")
def advanced_search_aggregations(
    payload: Annotated[SearchRequest, Depends(structured_search_payload)],
    principal: Principal = Depends(principal_from_request),
    connection: Connection = Depends(get_connection, scope="function"),
):
    return search_rows(connection, "aggregations", payload, session_id=principal.session_id, user_id=principal.user_id, endpoint="/api/v1/aggregations/advanced-search",
                       max_results=settings_cache.for_connection(connection)["SEARCH_RESULT_LIMIT"])


@app.get("/api/v1/aggregations/{aggregation_id}", response_model=AggregationDetailRead, tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.view", "aggregation.view")
def get_aggregation(aggregation_id: int, connection: Connection = Depends(get_connection, scope="function")):
    aggregation = get_or_404(connection, "aggregations", aggregation_id)
    physical_spaces.add_box_access(connection, aggregation)
    audit_governance_view_if_used(connection, "aggregation", aggregation)
    return aggregation


@app.get("/api/v1/aggregations/{aggregation_id}/capabilities", response_model=ResourceCapabilitiesRead, tags=["authorization"])
@operation_policy("resource_scoped", "aggregation.view", "aggregation.view")
def get_aggregation_capabilities(
    aggregation_id: int,
    connection: Connection = Depends(get_connection, scope="function"),
):
    resource = get_or_404(connection, "aggregations", aggregation_id)
    mappings = {
        "modify_metadata": ("aggregation.modify", "aggregation.modify_metadata"),
        "delete": ("aggregation.delete", "aggregation.delete"),
        "close": ("aggregation.close", "aggregation.close"),
        "reopen": ("aggregation.reopen", "aggregation.reopen"),
        "move": ("aggregation.move", "aggregation.move"),
        "reclassify": ("aggregation.reclassify", "aggregation.reclassify"),
        "change_security_level": ("aggregation.security_level.change", "aggregation.security_level.change"),
        "manage_acl": ("aggregation.acl.manage", "aggregation.acl.manage"),
        "change_vital_status": ("aggregation.vital_status.change", "aggregation.vital_status.change"),
        "change_location": ("aggregation.location.change", "aggregation.location.change"),
        "change_review_date": ("aggregation.review_date.change", "aggregation.review_date.change"),
        "add_child": ("aggregation.create_child", "aggregation.add_child"),
        "add_record": ("record.create", "aggregation.add_record"),
    }
    capabilities = {name: operation_allowed(connection, "aggregation", aggregation_id, *policy)
                    for name, policy in mappings.items()}
    capability_reasons = {}
    add_actions = ("add_child", "add_record")
    # For a visible aggregation the operation checks global privilege, type Use,
    # then the resource ACL (including the governance bypass).
    if not all(capabilities[action] for action in add_actions):
        grants = connection.execute(
            """SELECT user_has_global_privilege(current_user_id(),%s) AS add_child,
                      user_has_global_privilege(current_user_id(),%s) AS add_record,
                      user_passes_type_gate(current_user_id(),'aggregation',%s,%s,true) AS type_use""",
            (mappings["add_child"][0], mappings["add_record"][0], resource["type_id"], resource["security_level_id"]),
        ).fetchone()
        for action in add_actions:
            if not capabilities[action]:
                if not grants[action]:
                    capability_reasons[action] = "insufficient_privilege"
                elif not grants["type_use"]:
                    capability_reasons[action] = "insufficient_type_access"
                else:
                    capability_reasons[action] = "insufficient_resource_permission"
    if (capabilities["add_child"] or capabilities["add_record"]) and not has_creator_role_in_unit(
        connection, resource["owning_org_unit_id"],
    ):
        for action in add_actions:
            if capabilities[action]:
                capabilities[action] = False
                capability_reasons[action] = "creator_acl_role_not_eligible"
    capabilities["view"] = True
    capabilities["close"] = capabilities["close"] and resource["date_closed"] is None
    capabilities["reopen"] = capabilities["reopen"] and resource["date_closed"] is not None
    vital_descendants = connection.execute("SELECT aggregation_has_vital_descendants(%s) AS value", (aggregation_id,)).fetchone()["value"]
    capabilities["delete"] = capabilities["delete"] and not resource["is_vital"] and not vital_descendants
    hold_status = connection.execute(
        """SELECT count(*) effective_hold_count,
                  COALESCE(bool_or(preserve_resource_state),false) state_blocked
             FROM effective_holds_for_aggregation(%s)""", (aggregation_id,),
    ).fetchone()
    direct_holds = connection.execute(
        "SELECT count(*) count,COALESCE(bool_or(current_hold_actor_is_manager(hold_id)),false) any_manageable,COALESCE(bool_and(current_hold_actor_is_manager(hold_id)),true) all_manageable FROM hold_aggregation_assignments WHERE aggregation_id=%s",
        (aggregation_id,),
    ).fetchone()
    capabilities.update({
        "is_on_effective_hold": hold_status["effective_hold_count"] > 0,
        "resource_state_changes_blocked": hold_status["state_blocked"],
        "add_to_hold": bool(connection.execute("SELECT EXISTS(SELECT 1 FROM holds WHERE current_hold_actor_is_manager(id)) value").fetchone()["value"]),
        "remove_from_hold": direct_holds["count"] > 0 and direct_holds["any_manageable"],
        "remove_all_direct_hold_assignments": direct_holds["count"] > 0 and direct_holds["all_manageable"],
    })
    capabilities["effective_hold_count"] = hold_status["effective_hold_count"]
    if not capabilities["add_to_hold"]: capability_reasons["add_to_hold"]="hold_held_item_manager_required"
    if direct_holds["count"] and not capabilities["remove_from_hold"]: capability_reasons["remove_from_hold"]="hold_held_item_manager_required"
    if direct_holds["count"] and not capabilities["remove_all_direct_hold_assignments"]: capability_reasons["remove_all_direct_hold_assignments"]="not_all_direct_holds_manageable"
    if hold_status["effective_hold_count"]:
        capabilities["delete"] = False; capability_reasons["delete"] = "effective_hold_prevents_deletion"
    if hold_status["state_blocked"]:
        for name in ("modify_metadata","close","reopen","move","reclassify","change_vital_status","change_review_date"):
            capabilities[name] = False; capability_reasons[name] = "effective_hold_prevents_metadata_change"
    if resource["is_vital"]:
        capability_reasons["delete"] = "vital_resource_deletion_blocked"
    elif vital_descendants:
        capability_reasons["delete"] = "vital_descendant_deletion_blocked"
    capabilities["correct_ownership"] = bool(
        resource["parent_aggregation_id"] is None
        and connection.execute(
            """SELECT user_has_global_privilege(current_user_id(),'organization.ownership.correct')
                      AND EXISTS (
                        SELECT 1 FROM user_role_assignments assignment
                        JOIN roles role ON role.id=assignment.role_id
                        JOIN security_levels role_level ON role_level.id=role.security_level_id
                        JOIN security_levels resource_level ON resource_level.id=%s
                        WHERE assignment.user_id=current_user_id() AND role.is_information_governance
                          AND assignment.valid_from<=CURRENT_TIMESTAMP
                          AND (assignment.valid_until IS NULL OR assignment.valid_until>CURRENT_TIMESTAMP)
                          AND role_effectively_active(role.id)
                          AND role_level.level_number>=resource_level.level_number) AS allowed""",
            (resource["security_level_id"],),
        ).fetchone()["allowed"]
    )
    return {"resource_type": "aggregation", "resource_id": aggregation_id,
            "capabilities": capabilities, "capability_reasons": capability_reasons}


@app.patch("/api/v1/aggregations/{aggregation_id}", response_model=AggregationRead, tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.modify", "aggregation.modify_metadata",
                  conditional_resource_authorization={"type_access": "Use current aggregation type and any newly assigned type"})
def update_aggregation(
    aggregation_id: int,
    payload: AggregationUpdate, raw: JsonSource,
    request: Request,
    version: int = Depends(expected_version),
    connection: Connection = Depends(get_connection, scope="function"),
):
    # Coordinate policy/closure changes before acquiring any resource row lock.
    if payload.model_fields_set & {"classification_id", "parent_aggregation_id", "date_closed"}:
        connection.execute("SELECT pg_advisory_xact_lock(7357,1)")
        connection.execute("SELECT lock_hold_policy_shared()")
    acquire_continuity_shared_lock(connection)
    existing = lock_visible_resource(connection, "aggregation", aggregation_id)
    fields = payload.model_fields_set
    metadata_fields = {"aggregation_number", "type_id", "field_values", "title", "description", "date_opened"}
    if fields & metadata_fields:
        require_resource_operation(
            connection, "aggregation", aggregation_id,
            "aggregation.modify", "aggregation.modify_metadata",
        )
    if "parent_aggregation_id" in fields and payload.parent_aggregation_id != existing["parent_aggregation_id"]:
        require_resource_operation(connection, "aggregation", aggregation_id, "aggregation.move", "aggregation.move")
        if payload.parent_aggregation_id is None:
            require_global(connection, "aggregation.create_root")
        else:
            destination = require_resource_operation(connection, "aggregation", payload.parent_aggregation_id,
                                       "aggregation.move", "aggregation.receive_child")
            if destination["medium"] != existing["medium"]:
                raise _medium_error(
                    "aggregation_medium_mismatch",
                    "This aggregation and all its descendants must be compatible with the destination medium.",
                    source_medium=existing["medium"], destination_medium=destination["medium"],
                )
            if destination["owning_org_unit_id"] != existing["owning_org_unit_id"]:
                raise HTTPException(status_code=422, detail={
                    "code": "ownership_change_requires_confirmation",
                    "message": "Use the move command and confirm the organizational ownership change.",
                })
    if "medium" in fields and payload.medium != existing["medium"]:
        require_resource_operation(
            connection, "aggregation", aggregation_id,
            "aggregation.modify", "aggregation.modify_metadata",
        )
        compatible = connection.execute(
            "SELECT aggregation_medium_contents_compatible(%s,%s) AS value",
            (aggregation_id, payload.medium),
        ).fetchone()["value"]
        if not compatible:
            raise _medium_error(
                "aggregation_medium_contents_conflict",
                "The selected medium conflicts with contained aggregations, records or drafts.",
            )
        if existing["parent_aggregation_id"] is not None:
            parent = connection.execute(
                "SELECT medium FROM aggregations WHERE id=%s FOR UPDATE",
                (existing["parent_aggregation_id"],),
            ).fetchone()
            if parent and payload.medium != parent["medium"]:
                raise _medium_error(
                    "aggregation_medium_mismatch",
                    "A child aggregation must use the same medium as its parent.",
                    parent_medium=parent["medium"], requested_medium=payload.medium,
                )
        medium_change_reason = decode_change_reason(request.headers.get("X-Change-Reason", "")).strip()
        if not medium_change_reason:
            raise _medium_error(
                "medium_change_reason_required",
                "Enter a reason for changing this aggregation's medium.",
            )
        connection.execute("SELECT set_config('app.change_reason',%s,true)", (medium_change_reason,))
    if "classification_id" in fields and payload.classification_id != existing["classification_id"]:
        require_resource_operation(connection, "aggregation", aggregation_id,
                                   "aggregation.reclassify", "aggregation.reclassify")
    if "date_closed" in fields and payload.date_closed != existing["date_closed"]:
        privilege = "aggregation.close" if payload.date_closed is not None else "aggregation.reopen"
        require_resource_operation(connection, "aggregation", aggregation_id, privilege, privilege)
        if payload.date_closed is None and existing["date_closed"] is not None:
            reopen_reason = decode_change_reason(request.headers.get("X-Change-Reason", "")).strip()
            if not reopen_reason:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "reopen_reason_required",
                        "message": "Enter a reason for reopening this aggregation.",
                    },
                )
        if (
            payload.date_closed is not None
            and existing["date_closed"] is None
            and payload.date_closed < existing["date_opened"]
        ):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "closure_before_opening",
                    "message": (
                        "This aggregation cannot be closed before its opening date. "
                        "Choose a closing date that is the same as or later than the opening date."
                    ),
                    "date_opened": existing["date_opened"].isoformat(),
                    "requested_date_closed": payload.date_closed.isoformat(),
                },
            )
    if "security_level_id" in fields and payload.security_level_id != existing["security_level_id"]:
        require_resource_operation(connection, "aggregation", aggregation_id,
                                   "aggregation.security_level.change", "aggregation.security_level.change")
        require_clearance_for_level(connection, payload.security_level_id)
        if not decode_change_reason(request.headers.get("X-Change-Reason", "")).strip():
            raise HTTPException(status_code=422, detail="X-Change-Reason is required when changing a security level")
    new_level_id = payload.security_level_id if "security_level_id" in payload.model_fields_set else None
    reason, old_number, new_number = validate_security_level_change(
        connection, request, existing["security_level_id"], new_level_id
    )
    if new_level_id is not None and new_number < old_number:
        require_global(connection, "security.resource.downgrade")
    values, prepared = typed_metadata.prepare_update(
        connection, "aggregation", existing, payload, raw, metadata_fields | {"medium"},
    )
    updated = update_row(
        connection, "aggregations", aggregation_id, values, version
    )
    if "medium" in fields and payload.medium != existing["medium"]:
        connection.execute(
            "SELECT append_domain_event('aggregation',%s,'MEDIUM_CHANGED',%s::jsonb,%s)",
            (aggregation_id, Jsonb({"old_medium": existing["medium"], "new_medium": payload.medium}), medium_change_reason),
        )
    append_security_level_event(
        connection, entity_type="aggregation", entity_id=aggregation_id,
        old_security_level_id=existing["security_level_id"], new_security_level_id=new_level_id,
        old_level_number=old_number, new_level_number=new_number, reason=reason,
    )
    return typed_metadata.finish_metadata(connection,"aggregation",updated,prepared) if prepared else updated


@app.delete("/api/v1/aggregations/{aggregation_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.delete", "aggregation.delete")
def delete_aggregation(aggregation_id: int, version: int = Depends(expected_version), connection: Connection = Depends(get_connection, scope="function")):
    require_resource_operation(connection, "aggregation", aggregation_id,
                               "aggregation.delete", "aggregation.delete")
    delete_row(connection, "aggregations", aggregation_id, version)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/v1/aggregations/{aggregation_id}/vital-status", response_model=AggregationRead, tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.view", "aggregation.view")
def change_aggregation_vital_status(aggregation_id: int, payload: VitalStatusChange, version: int = Depends(expected_version), connection: Connection = Depends(get_connection, scope="function")):
    existing = require_resource_operation(connection, "aggregation", aggregation_id, "aggregation.vital_status.change", "aggregation.vital_status.change")
    if existing["is_vital"] == payload.is_vital:
        return get_or_404(connection, "aggregations", aggregation_id)
    connection.execute("SELECT set_config('app.vital_status_change_authorized','authorized',true),set_config('app.suppress_ordinary_history','authorized',true),set_config('app.change_reason',%s,true)", (payload.reason,))
    updated = update_row(connection, "aggregations", aggregation_id, {"is_vital": payload.is_vital}, version)
    connection.execute("SELECT append_domain_event('aggregation',%s,'VITAL_STATUS_CHANGED',%s::jsonb,%s)", (aggregation_id, Jsonb({"old_is_vital": existing["is_vital"], "new_is_vital": payload.is_vital, "authorization_basis": "governed"}), payload.reason))
    return updated


@app.post("/api/v1/aggregations/{aggregation_id}/location", response_model=AggregationRead, tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def change_aggregation_location(aggregation_id: int, payload: AggregationLocationChange, command_id: Annotated[UUID | None,Header(alias="Idempotency-Key")] = None, version: int = Depends(expected_version), connection: Connection = Depends(get_connection, scope="function")):
    return physical_placement.unit_change(connection,aggregation_id,
        payload.model_dump(exclude={"reason"},exclude_unset=True),version,payload.reason,command_id)


@app.post("/api/v1/aggregations/{aggregation_id}/location-preview", response_model=AggregationLocationPreviewRead, tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def preview_aggregation_location_change(aggregation_id: int, payload: AggregationLocationPreview, connection: Connection = Depends(get_connection, scope="function")):
    return physical_placement.unit_preview(connection,aggregation_id,payload.model_dump(exclude_unset=True))


@app.post("/api/v1/aggregations/{aggregation_id}/review-date", response_model=AggregationRead, tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.view", "aggregation.view")
def change_aggregation_review_date(aggregation_id: int, payload: ReviewDateChange, version: int = Depends(expected_version), connection: Connection = Depends(get_connection, scope="function")):
    existing = require_resource_operation(connection, "aggregation", aggregation_id, "aggregation.review_date.change", "aggregation.review_date.change")
    if existing["date_of_next_review"] == payload.date_of_next_review:
        return get_or_404(connection, "aggregations", aggregation_id)
    connection.execute("SELECT set_config('app.review_date_change_authorized','authorized',true),set_config('app.suppress_ordinary_history','authorized',true),set_config('app.change_reason',%s,true)", (payload.reason,))
    updated = update_row(connection, "aggregations", aggregation_id, {"date_of_next_review": payload.date_of_next_review}, version)
    connection.execute("SELECT append_domain_event('aggregation',%s,'REVIEW_DATE_CHANGED',%s::jsonb,%s)", (aggregation_id, Jsonb({"old_date_of_next_review": existing["date_of_next_review"].isoformat() if existing["date_of_next_review"] else None, "new_date_of_next_review": payload.date_of_next_review.isoformat() if payload.date_of_next_review else None, "authorization_basis": "governed"}), payload.reason))
    return updated


@app.post("/api/v1/records", response_model=RecordRead, status_code=status.HTTP_201_CREATED, tags=["records"])
@operation_policy("resource_scoped", "record.create", "aggregation.add_record",
                  conditional_resource_authorization={"type_access": "Use selected record type and parent aggregation type"})
def create_record(payload: RecordCreate, raw: JsonSource, submission_key: DirectSubmission, request:Request, connection: Connection = Depends(get_connection, scope="function")):
    acquire_continuity_shared_lock(connection)
    require_global(connection,"record.create")
    submission=creation_requests.begin(connection,submission_key,"record.create",raw)
    earlier=creation_requests.replay(connection,submission)
    if earlier is not None:
        return earlier
    # The resource-operation gate and native medium/ownership guards require
    # FOR UPDATE. Taking KEY SHARE first lets concurrent creators deadlock
    # while upgrading the same parent. Acquire the final mode before counters.
    parent = connection.execute(
        "SELECT id,medium FROM aggregations WHERE id=%s FOR UPDATE", (payload.aggregation_id,),
    ).fetchone()
    if parent is None:
        raise HTTPException(status_code=409, detail="referenced aggregation does not exist")
    require_resource_operation(connection, "aggregation", payload.aggregation_id,
                               "record.create", "aggregation.add_record")
    selected_role = _select_creator_role(
        connection, payload.creator_acl_role_id, payload.aggregation_id,
    )
    level_id = payload.security_level_id or connection.execute(
        "SELECT lowest_security_level_id() AS id"
    ).fetchone()["id"]
    require_clearance_for_level(connection, level_id)
    _set_record_creator(connection, selected_role)
    values = payload.model_dump(exclude={"creator_acl_role_id","field_values","generation_intent"})
    values["medium"] = _resolved_record_medium(parent, payload.medium)
    row=_create_generated_resource(connection,"record",payload,raw,selected_role,level_id,values)
    creation_requests.complete(connection,submission,"record",[row],row)
    creation_requests.finished(request)
    return row


def _create_generated_resource(connection,kind,payload,raw,selected_role,level_id,values):
    typed_metadata.authorize_creation(connection,kind,payload.type_id,level_id)
    batch=CreationBatch(connection,kind,payload.type_id,lambda:generation_context(connection,
        parent_id=payload.aggregation_id if kind=="record" else payload.parent_aggregation_id,
        classification_id=None if kind=="record" else payload.classification_id,
        owner_org_unit_id=selected_role["org_unit_id"],role_id=selected_role["role_id"]))
    normalize_create_text(kind,values,payload.generation_intent)
    batch.add(values,typed_metadata.creation_defaults(connection,kind,payload.type_id,raw),intent=payload.generation_intent)

    def store(index,item,prepared):
        row=create_row(connection,kind+"s",item.values)
        return typed_metadata.finish_metadata(connection,kind,row,prepared)

    return persist_batch(connection,batch,payload.type_id,store)[0]


def _set_record_creator(connection: Connection, selected_role: dict) -> None:
    connection.execute(
        "SELECT set_config('app.creator_acl_role_id',%s,true),set_config('app.event_metadata',%s,true)",
        (str(selected_role["role_id"]), json.dumps({
            "creator_acl_role_id": selected_role["role_id"],
            "creator_acl_role_code": selected_role["role_code"],
            "creator_org_unit_id": selected_role["org_unit_id"],
        })),
    )


@app.get("/api/v1/records", response_model=list[RecordRead], tags=["records"])
@operation_policy("resource_scoped", "record.view", "record.view")
def list_records(
    aggregation_id: int | None = None,
    owning_org_unit_id: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    connection: Connection = Depends(get_connection, scope="function"),
):
    if aggregation_id is not None and connection.execute(
        "SELECT 1 FROM aggregations WHERE id=%s AND current_user_can_view_aggregation(id)",
        (aggregation_id,),
    ).fetchone() is None:
        return []
    return list_rows(
        connection,
        "records",
        limit=limit,
        offset=offset,
        filters={"aggregation_id": aggregation_id,
                 "owning_org_unit_id": owning_org_unit_id},
    )


@app.post(
    "/api/v1/records/search",
    response_model=None,
    tags=["records"],
)
@operation_policy("resource_scoped", "record.view", "record.view")
def search_records(
    payload: Annotated[SearchRequest, Depends(structured_search_payload)],
    display_filter: str | None = None,
    principal: Principal = Depends(principal_from_request),
    connection: Connection = Depends(get_connection, scope="function"),
):
    return search_rows(connection, "records", payload, session_id=principal.session_id, user_id=principal.user_id, endpoint="/api/v1/records/search", display_filter=display_filter)


@app.post("/api/v1/records/advanced-search", response_model=None, tags=["records"])
@operation_policy("resource_scoped", "record.view", "record.view")
def advanced_search_records(
    payload: Annotated[SearchRequest, Depends(structured_search_payload)],
    principal: Principal = Depends(principal_from_request),
    connection: Connection = Depends(get_connection, scope="function"),
):
    return search_rows(connection, "records", payload, session_id=principal.session_id, user_id=principal.user_id, endpoint="/api/v1/records/advanced-search",
                       max_results=settings_cache.for_connection(connection)["SEARCH_RESULT_LIMIT"])


@app.get("/api/v1/records/{record_id}", response_model=RecordRead, tags=["records"])
@operation_policy("resource_scoped", "record.view", "record.view")
def get_record(record_id: int, connection: Connection = Depends(get_connection, scope="function")):
    record = get_or_404(connection, "records", record_id)
    audit_governance_view_if_used(connection, "record", record)
    return record


@app.get("/api/v1/records/{record_id}/capabilities", response_model=ResourceCapabilitiesRead, tags=["authorization"])
@operation_policy("resource_scoped", "record.view", "record.view")
def get_record_capabilities(
    record_id: int,
    connection: Connection = Depends(get_connection, scope="function"),
):
    record = get_or_404(connection, "records", record_id)
    component_metadata = connection.execute(
        "SELECT current_user_can_list_record_components(%s) AS allowed", (record_id,),
    ).fetchone()["allowed"]
    mappings = {
        "modify_metadata": ("record.modify", "record.modify_metadata"),
        "delete": ("record.delete", "record.delete"),
        "move": ("record.move", "record.move"),
        "change_security_level": ("record.security_level.change", "record.security_level.change"),
        "manage_acl": ("record.acl.manage", "record.acl.manage"),
        "change_vital_status": ("record.vital_status.change", "record.vital_status.change"),
        "change_review_date": ("record.review_date.change", "record.review_date.change"),
        "view_component": ("record.component.view", "record.component.view"),
        "download_component": ("record.component.download", "record.component.download"),
        "add_component": ("record.component.add", "record.component.add"),
        "replace_component": ("record.component.replace", "record.component.replace"),
        "remove_component": ("record.component.remove", "record.component.remove"),
        "reorder_components": ("record.component.reorder", "record.component.reorder"),
        "share_component": ("record.component.share", "record.component.share"),
        "print_component": ("record.component.print", "record.component.print"),
        "reindex_components": ("record.component.reindex", "record.component.view"),
    }
    capabilities = {name: operation_allowed(connection, "record", record_id, *policy)
                    for name, policy in mappings.items()}
    capabilities.update({"view": True, "list_components": component_metadata})
    if component_metadata:
        capabilities.update(component_summary(
            connection, record_id, can_view=capabilities["view_component"],
        ))
    capability_reasons = {}
    hold_status = connection.execute(
        """SELECT count(*) effective_hold_count,
                  COALESCE(bool_or(preserve_resource_state),false) state_blocked
             FROM effective_holds_for_record(%s)""", (record_id,),
    ).fetchone()
    direct_holds = connection.execute(
        "SELECT count(*) count,COALESCE(bool_or(current_hold_actor_is_manager(hold_id)),false) any_manageable,COALESCE(bool_and(current_hold_actor_is_manager(hold_id)),true) all_manageable FROM hold_record_assignments WHERE record_id=%s",
        (record_id,),
    ).fetchone()
    capabilities.update({
        "is_on_effective_hold": hold_status["effective_hold_count"] > 0,
        "resource_state_changes_blocked": hold_status["state_blocked"],
        "add_to_hold": bool(connection.execute("SELECT EXISTS(SELECT 1 FROM holds WHERE current_hold_actor_is_manager(id)) value").fetchone()["value"]),
        "remove_from_hold": direct_holds["count"] > 0 and direct_holds["any_manageable"],
        "remove_all_direct_hold_assignments": direct_holds["count"] > 0 and direct_holds["all_manageable"],
    })
    capabilities["effective_hold_count"] = hold_status["effective_hold_count"]
    if not capabilities["add_to_hold"]: capability_reasons["add_to_hold"]="hold_held_item_manager_required"
    if direct_holds["count"] and not capabilities["remove_from_hold"]: capability_reasons["remove_from_hold"]="hold_held_item_manager_required"
    if direct_holds["count"] and not capabilities["remove_all_direct_hold_assignments"]: capability_reasons["remove_all_direct_hold_assignments"]="not_all_direct_holds_manageable"
    if hold_status["effective_hold_count"]:
        capabilities["delete"] = False; capability_reasons["delete"] = "effective_hold_prevents_deletion"
        for name in ("add_component","replace_component","remove_component","reorder_components"):
            capabilities[name] = False; capability_reasons[name] = "effective_hold_prevents_component_" + ({"add_component":"addition","replace_component":"replacement","remove_component":"deletion","reorder_components":"reordering"}[name])
    if hold_status["state_blocked"]:
        for name in ("modify_metadata","move","change_vital_status","change_review_date"):
            capabilities[name] = False; capability_reasons[name] = "effective_hold_prevents_metadata_change"
    if record["medium"] == "physical":
        capabilities["add_component"] = False
        capabilities["replace_component"] = False
        capability_reasons["add_component"] = "physical_record_disallows_digital_components"
        capability_reasons["replace_component"] = "physical_record_disallows_digital_components"
    if record["is_vital"]:
        capabilities["delete"] = False
        capability_reasons["delete"] = "vital_resource_deletion_blocked"
    return {"resource_type": "record", "resource_id": record_id,
            "capabilities": capabilities, "capability_reasons": capability_reasons}


@app.patch("/api/v1/records/{record_id}", response_model=RecordRead, tags=["records"])
@operation_policy("resource_scoped", "record.modify", "record.modify_metadata",
                  conditional_resource_authorization={"type_access": "Use current record type and any newly assigned type"})
def update_record(
    record_id: int,
    payload: RecordUpdate, raw: JsonSource,
    request: Request,
    version: int = Depends(expected_version),
    connection: Connection = Depends(get_connection, scope="function"),
):
    acquire_continuity_shared_lock(connection)
    existing = lock_visible_resource(connection, "record", record_id)
    fields = payload.model_fields_set
    metadata_fields = {"record_number", "type_id", "field_values", "title", "description", "date_originated"}
    if fields & metadata_fields:
        require_resource_operation(
            connection, "record", record_id, "record.modify", "record.modify_metadata",
        )
    destination = None
    if "aggregation_id" in fields and payload.aggregation_id != existing["aggregation_id"]:
        require_resource_operation(connection, "record", record_id, "record.move", "record.move")
        destination = require_resource_operation(connection, "aggregation", payload.aggregation_id,
                                   "record.move", "aggregation.receive_record")
        if destination["owning_org_unit_id"] != existing["owning_org_unit_id"]:
            raise HTTPException(status_code=422, detail={
                "code": "ownership_change_requires_confirmation",
                "message": "Use the move command and confirm the organizational ownership change.",
            })
    if "medium" in fields and payload.medium != existing["medium"]:
        require_resource_operation(
            connection, "record", record_id, "record.modify", "record.modify_metadata",
        )
        if payload.medium == "physical" and connection.execute(
            "SELECT 1 FROM digital_components WHERE record_id=%s LIMIT 1", (record_id,),
        ).fetchone():
            raise _medium_error(
                "physical_record_has_digital_components",
                "Remove all digital components before changing this record to physical.",
            )
        medium_change_reason = decode_change_reason(request.headers.get("X-Change-Reason", "")).strip()
        if not medium_change_reason:
            raise _medium_error(
                "medium_change_reason_required",
                "Enter a reason for changing this record's medium.",
            )
        connection.execute(
            "SELECT set_config('app.change_reason',%s,true)", (medium_change_reason,),
        )
    if destination is None:
        parent_id = payload.aggregation_id if "aggregation_id" in fields else existing["aggregation_id"]
        destination = connection.execute(
            "SELECT id,medium FROM aggregations WHERE id=%s FOR UPDATE", (parent_id,),
        ).fetchone()
    resulting_medium = payload.medium if "medium" in fields else existing["medium"]
    _resolved_record_medium(destination, resulting_medium)
    if "security_level_id" in fields and payload.security_level_id != existing["security_level_id"]:
        require_resource_operation(connection, "record", record_id,
                                   "record.security_level.change", "record.security_level.change")
        require_clearance_for_level(connection, payload.security_level_id)
        if not decode_change_reason(request.headers.get("X-Change-Reason", "")).strip():
            raise HTTPException(status_code=422, detail="X-Change-Reason is required when changing a security level")
    new_level_id = payload.security_level_id if "security_level_id" in payload.model_fields_set else None
    reason, old_number, new_number = validate_security_level_change(
        connection, request, existing["security_level_id"], new_level_id
    )
    if new_level_id is not None and new_number < old_number:
        require_global(connection, "security.resource.downgrade")
    values, prepared = typed_metadata.prepare_update(
        connection, "record", existing, payload, raw, metadata_fields | {"medium"},
    )
    updated = update_row(connection, "records", record_id, values, version)
    if "medium" in fields and payload.medium != existing["medium"]:
        connection.execute(
            "SELECT append_domain_event('record',%s,'MEDIUM_CHANGED',%s::jsonb,%s)",
            (record_id, Jsonb({"old_medium": existing["medium"], "new_medium": payload.medium}),
             medium_change_reason),
        )
    append_security_level_event(
        connection, entity_type="record", entity_id=record_id,
        old_security_level_id=existing["security_level_id"], new_security_level_id=new_level_id,
        old_level_number=old_number, new_level_number=new_number, reason=reason,
    )
    return typed_metadata.finish_metadata(connection,"record",updated,prepared) if prepared else updated


@app.delete("/api/v1/records/{record_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["records"])
@operation_policy("resource_scoped", "record.delete", "record.delete")
def delete_record(record_id: int, version: int = Depends(expected_version), connection: Connection = Depends(get_connection, scope="function")):
    require_resource_operation(connection, "record", record_id, "record.delete", "record.delete")
    delete_row(connection, "records", record_id, version)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/v1/records/{record_id}/vital-status", response_model=RecordRead, tags=["records"])
@operation_policy("resource_scoped", "record.view", "record.view")
def change_record_vital_status(record_id: int, payload: VitalStatusChange, version: int = Depends(expected_version), connection: Connection = Depends(get_connection, scope="function")):
    existing = require_resource_operation(connection, "record", record_id, "record.vital_status.change", "record.vital_status.change")
    if existing["is_vital"] == payload.is_vital:
        return get_or_404(connection, "records", record_id)
    connection.execute("SELECT set_config('app.vital_status_change_authorized','authorized',true),set_config('app.suppress_ordinary_history','authorized',true),set_config('app.change_reason',%s,true)", (payload.reason,))
    updated = update_row(connection, "records", record_id, {"is_vital": payload.is_vital}, version)
    connection.execute("SELECT append_domain_event('record',%s,'VITAL_STATUS_CHANGED',%s::jsonb,%s)", (record_id, Jsonb({"old_is_vital": existing["is_vital"], "new_is_vital": payload.is_vital, "authorization_basis": "governed"}), payload.reason))
    return updated


@app.post("/api/v1/records/{record_id}/review-date", response_model=RecordRead, tags=["records"])
@operation_policy("resource_scoped", "record.view", "record.view")
def change_record_review_date(record_id: int, payload: ReviewDateChange, version: int = Depends(expected_version), connection: Connection = Depends(get_connection, scope="function")):
    existing = require_resource_operation(connection, "record", record_id, "record.review_date.change", "record.review_date.change")
    if existing["date_of_next_review"] == payload.date_of_next_review:
        return get_or_404(connection, "records", record_id)
    connection.execute("SELECT set_config('app.review_date_change_authorized','authorized',true),set_config('app.suppress_ordinary_history','authorized',true),set_config('app.change_reason',%s,true)", (payload.reason,))
    updated = update_row(connection, "records", record_id, {"date_of_next_review": payload.date_of_next_review}, version)
    connection.execute("SELECT append_domain_event('record',%s,'REVIEW_DATE_CHANGED',%s::jsonb,%s)", (record_id, Jsonb({"old_date_of_next_review": existing["date_of_next_review"].isoformat() if existing["date_of_next_review"] else None, "new_date_of_next_review": payload.date_of_next_review.isoformat() if payload.date_of_next_review else None, "authorization_basis": "governed"}), payload.reason))
    return updated


def _effective_closure(connection: Connection, aggregation_id: int) -> dict | None:
    return connection.execute(
        """WITH RECURSIVE ancestry AS (
             SELECT id,parent_aggregation_id,date_closed,0 AS depth FROM aggregations WHERE id=%s
             UNION ALL SELECT parent.id,parent.parent_aggregation_id,parent.date_closed,child.depth+1
             FROM aggregations parent JOIN ancestry child ON child.parent_aggregation_id=parent.id)
           SELECT id,date_closed FROM ancestry WHERE date_closed IS NOT NULL ORDER BY depth LIMIT 1""",
        (aggregation_id,),
    ).fetchone()


def _closure_details(connection: Connection, aggregation_id: int) -> dict | None:
    closure = _effective_closure(connection, aggregation_id)
    if closure is None:
        return None
    source = connection.execute(
        """SELECT id, aggregation_number, title, date_closed FROM aggregations
           WHERE id=%s AND current_user_can_view_aggregation(id)""",
        (closure["id"],),
    ).fetchone()
    return source if source else {"restricted": True}


@app.get("/api/v1/records/{record_id}/effective-closure", tags=["records"])
@operation_policy("resource_scoped", "record.view", "record.view")
def get_effective_record_closure(record_id: int, connection: Connection = Depends(get_connection, scope="function")):
    record = require_resource_operation(connection, "record", record_id, "record.view", "record.view", lock=False)
    return {"closure": _closure_details(connection, record["aggregation_id"])}


@app.get("/api/v1/aggregations/{aggregation_id}/effective-closure", tags=["aggregations"])
@operation_policy("resource_scoped", "aggregation.view", "aggregation.view")
def get_effective_aggregation_closure(
    aggregation_id: int,
    connection: Connection = Depends(get_connection, scope="function"),
):
    """Return only the nearest closure needed by collection and component UIs.

    This deliberately avoids requiring clients to download the aggregation
    hierarchy merely to determine whether one resource is effectively closed.
    """
    require_resource_operation(
        connection, "aggregation", aggregation_id,
        "aggregation.view", "aggregation.view",
        lock=False,
    )
    return {"closure": _closure_details(connection, aggregation_id)}


def _governance_basis(connection: Connection, security_level_ids: list[int]) -> list[dict]:
    return list(connection.execute(
        """SELECT DISTINCT role.id,role.code,role.name,level.level_number
           FROM user_role_assignments assignment JOIN roles role ON role.id=assignment.role_id
           JOIN security_levels level ON level.id=role.security_level_id
           JOIN security_levels required ON required.id=ANY(%s)
           WHERE assignment.user_id=current_user_id() AND role.is_information_governance
             AND assignment.valid_from<=CURRENT_TIMESTAMP
             AND (assignment.valid_until IS NULL OR assignment.valid_until>CURRENT_TIMESTAMP)
             AND role_effectively_active(role.id) AND level.level_number>=required.level_number
           ORDER BY role.id""", (security_level_ids,),
    ).fetchall())


@app.post("/api/v1/records/{record_id}/correct-placement", response_model=RecordRead, tags=["records"])
@operation_policy("resource_scoped", "closure.correct_record_placement", "record.move")
def correct_record_placement(
    record_id: int, payload: RecordPlacementCorrection, request: Request,
    version: int = Depends(expected_version),
    connection: Connection = Depends(get_connection, scope="function"),
):
    source = require_resource_operation(connection, "record", record_id, "record.move", "record.move")
    reason = decode_change_reason(request.headers.get("X-Change-Reason", "")).strip()
    if not reason:
        raise HTTPException(status_code=422, detail="X-Change-Reason is required")
    destination = require_closed_placement_correction(
        connection, payload.destination_aggregation_id, source["security_level_id"], "record.move",
    )
    closure = _effective_closure(connection, destination["id"])
    if closure is None:
        raise HTTPException(status_code=409, detail="destination is not effectively closed; use the ordinary move operation")
    if source["aggregation_id"] == destination["id"]:
        raise HTTPException(status_code=409, detail="record is already in the destination aggregation")
    basis = _governance_basis(connection, [source["security_level_id"], destination["security_level_id"]])
    connection.execute(
        "SELECT set_config('app.closed_record_placement_correction','authorized',true), set_config('app.change_reason',%s,true)",
        (reason,),
    )
    moved = update_row(connection, "records", record_id, {"aggregation_id": destination["id"]}, version)
    connection.execute(
        "SELECT append_domain_event('record',%s,'CLOSED_AGGREGATION_RECORD_CORRECTED',%s::jsonb,%s)",
        (record_id, Jsonb({"source_aggregation_id": source["aggregation_id"],
                          "destination_aggregation_id": destination["id"],
                          "effective_closure_aggregation_id": closure["id"],
                          "effective_closure_date": closure["date_closed"].isoformat(),
                          "closure_date_unchanged": True,
                          "authorization_basis": "information_governance",
                          "governance_roles": basis}), reason),
    )
    return moved


def _open_draft(connection: Connection, draft_id: int, *, lock: bool = False) -> dict:
    # A draft, including its staged components, is the in-progress record
    # creation package. Re-evaluate record.create on every operation so a
    # privilege removed after the draft was opened takes effect immediately.
    require_global(connection, "record.create")
    require_draft_owner(connection, draft_id)
    suffix = " FOR UPDATE" if lock else ""
    draft = connection.execute(
        f"SELECT * FROM record_drafts WHERE id = %s{suffix}", (draft_id,)
    ).fetchone()
    if draft is None:
        raise HTTPException(status_code=404, detail="record draft not found")
    if draft["expires_at"] <= datetime.now(draft["expires_at"].tzinfo):
        raise HTTPException(status_code=410, detail="record draft has expired")
    return draft


@app.post("/api/v1/record-drafts", response_model=RecordDraftRead, status_code=201, tags=["record drafts"])
@operation_policy("resource_scoped", "record.create")
def create_record_draft(payload: RecordDraftCreate, connection: Connection = Depends(get_connection, scope="function")):
    require_global(connection, "record.create")
    values = payload.model_dump(exclude_none=True)
    intent=values.pop("generation_intent",{})
    normalize_create_text("record",values,intent,draft=True)
    values["generation_intent"]=Jsonb(intent)
    if payload.aggregation_id is not None:
        parent = connection.execute(
            "SELECT id,medium FROM aggregations WHERE id=%s FOR UPDATE",
            (payload.aggregation_id,),
        ).fetchone()
        if parent is None:
            raise HTTPException(status_code=409, detail="referenced aggregation does not exist")
        values["medium"] = _resolved_record_medium(parent, payload.medium)
    values["owner_user_id"] = connection.execute("SELECT current_user_id() AS id").fetchone()["id"]
    if not values:
        return connection.execute("INSERT INTO record_drafts DEFAULT VALUES RETURNING *").fetchone()
    return create_row(connection, "record_drafts", values)


@app.get("/api/v1/record-drafts/{draft_id}", response_model=RecordDraftRead, tags=["record drafts"])
@operation_policy("resource_scoped", "record.create")
def get_record_draft(draft_id: int, connection: Connection = Depends(get_connection, scope="function")):
    return _open_draft(connection, draft_id)


@app.patch("/api/v1/record-drafts/{draft_id}", response_model=RecordDraftRead, tags=["record drafts"])
@operation_policy("resource_scoped", "record.create")
def update_record_draft(draft_id: int, payload: RecordDraftUpdate, connection: Connection = Depends(get_connection, scope="function")):
    draft = _open_draft(connection, draft_id)
    values = payload.model_dump(exclude_unset=True)
    supplied_intent="generation_intent" in values
    intent=values.pop("generation_intent",dict(draft["generation_intent"]))
    if not supplied_intent and "record_number" in values and values["record_number"]!=draft["record_number"]:
        intent.pop("record_number",None)
    normalize_create_text("record",values,intent,draft=True)
    if supplied_intent or intent!=draft["generation_intent"]:
        values["generation_intent"]=Jsonb(intent)
    messaging_capture.validate_medium(connection, draft_id, values.get("medium", draft["medium"]))
    aggregation_id = values.get("aggregation_id", draft["aggregation_id"])
    if aggregation_id is not None:
        parent = connection.execute(
            "SELECT id,medium FROM aggregations WHERE id=%s FOR UPDATE", (aggregation_id,),
        ).fetchone()
        if parent is None:
            raise HTTPException(status_code=409, detail="referenced aggregation does not exist")
        values["medium"] = _resolved_record_medium(
            parent, values.get("medium", draft.get("medium")),
        )
    if values.get("medium") == "physical" and draft.get("medium") != "physical" and connection.execute(
        "SELECT 1 FROM record_draft_components WHERE draft_id=%s LIMIT 1", (draft_id,),
    ).fetchone():
        raise _medium_error(
            "physical_record_has_staged_components",
            "Remove all staged digital files before changing this draft to physical.",
        )
    if not values:
        return _open_draft(connection, draft_id)
    assignments = ", ".join(f"{key} = %s" for key in values)
    return connection.execute(
        f"UPDATE record_drafts SET {assignments} WHERE id = %s RETURNING *",
        (*values.values(), draft_id),
    ).fetchone()


@app.delete("/api/v1/record-drafts/{draft_id}", status_code=204, tags=["record drafts"])
@operation_policy("resource_scoped", "record.create")
def discard_record_draft(draft_id: int, connection: Connection = Depends(get_connection, scope="function")):
    _open_draft(connection, draft_id, lock=True)
    connection.execute("DELETE FROM record_drafts WHERE id = %s", (draft_id,))
    return Response(status_code=204)


@app.get("/api/v1/record-drafts/{draft_id}/components", response_model=list[RecordDraftComponentRead], tags=["record drafts"])
@operation_policy("resource_scoped", "record.create")
def list_record_draft_components(draft_id: int, connection: Connection = Depends(get_connection, scope="function")):
    _open_draft(connection, draft_id)
    return list(connection.execute(
        """SELECT id, draft_id, component_order, file_name, date_created,
                  date_originated, mime_type, size_in_bytes, checksum_algo,
                  checksum_value, 'staged' AS content_status,
                  'temporary' AS storage_backend
           FROM record_draft_components WHERE draft_id = %s ORDER BY component_order""",
        (draft_id,),
    ).fetchall())


@app.delete("/api/v1/record-drafts/{draft_id}/components/{component_id}/rendition", status_code=204, tags=["record drafts"])
@app.head("/api/v1/record-drafts/{draft_id}/components/{component_id}/rendition", include_in_schema=False)
@app.get("/api/v1/record-drafts/{draft_id}/components/{component_id}/rendition", tags=["record drafts"])
@operation_policy("resource_scoped", "record.create")
def view_record_draft_component(
    draft_id: int, component_id: int, request: Request,
    connection: Connection = Depends(get_connection, scope="function"),
):
    # Staging is the private record-creation package, not a saved record whose
    # permissions could be inferred from ownership. Recheck the existing draft
    # policy on every request, including HEAD and byte-range requests.
    _open_draft(connection, draft_id)
    component = connection.execute(
        "SELECT * FROM record_draft_components WHERE id=%s AND draft_id=%s FOR SHARE",
        (component_id, draft_id),
    ).fetchone()
    if component is None:raise HTTPException(404, detail="record draft component not found")
    if component['content_status'] != 'available':
        raise HTTPException(409, detail="draft component upload is not complete")
    return _rendition_response(component, request, connection, draft=True)


@app.post("/api/v1/record-drafts/{draft_id}/components", response_model=RecordDraftComponentRead, status_code=201, tags=["record drafts"])
@operation_policy("resource_scoped", "record.create")
def upload_record_draft_component(
    draft_id: int,
    file: UploadFile = File(...),
    component_order: int = Form(..., gt=0),
    date_originated: datetime | None = Form(default=None),
    connection: Connection = Depends(get_connection, scope="function"),
):
    draft = _open_draft(connection, draft_id, lock=True)
    messaging_capture.protect_components(connection, draft_id)
    _require_draft_accepts_components(draft)
    content_settings = settings_cache.for_connection(connection)
    inspected = inspect_upload(file, content_settings)
    component = connection.execute(
        """INSERT INTO record_draft_components
               (draft_id, component_order, file_name, date_originated, mime_type,
                size_in_bytes, checksum_algo, checksum_value, content_status)
           VALUES (%s, %s, %s, COALESCE(%s, CURRENT_TIMESTAMP), %s, %s, 'sha256', %s, 'uploading')
           RETURNING id""",
        (draft_id, component_order, file.filename or "unnamed", date_originated,
         file.content_type or "application/octet-stream", inspected.size_in_bytes,
         inspected.checksum_value),
    ).fetchone()
    configured_storage().store_draft_upload(connection, component["id"], file, settings=content_settings)
    component = connection.execute(
        """SELECT id, draft_id, component_order, file_name, date_created,
                  date_originated, mime_type, size_in_bytes, checksum_algo,
                  checksum_value, 'staged' AS content_status,
                  'temporary' AS storage_backend
           FROM record_draft_components WHERE id = %s""",
        (component["id"],),
    ).fetchone()
    connection.execute("UPDATE record_drafts SET date_updated = CURRENT_TIMESTAMP WHERE id = %s", (draft_id,))
    return component


def _reorder_components(connection: Connection, table: str, parent_column: str, parent_id: int, payload: ComponentReorderRequest) -> None:
    requested = {item.id: item.component_order for item in payload.components}
    if len(requested) != len(payload.components) or set(requested.values()) != set(range(1, len(requested) + 1)):
        raise HTTPException(status_code=422, detail="component order must contain each position from 1 through the component count")
    existing = {
        row["id"] for row in connection.execute(
            f"SELECT id FROM {table} WHERE {parent_column} = %s FOR UPDATE", (parent_id,)
        ).fetchall()
    }
    if existing != set(requested):
        raise HTTPException(status_code=422, detail="component list must contain every component exactly once")
    connection.execute("SET CONSTRAINTS ALL DEFERRED")
    for component_id, position in requested.items():
        connection.execute(
            f"UPDATE {table} SET component_order = %s WHERE id = %s", (position, component_id)
        )


@app.put("/api/v1/record-drafts/{draft_id}/components/order", status_code=204, tags=["record drafts"])
@operation_policy("resource_scoped", "record.create")
def reorder_record_draft_components(draft_id: int, payload: ComponentReorderRequest, connection: Connection = Depends(get_connection, scope="function")):
    _open_draft(connection, draft_id, lock=True)
    messaging_capture.protect_components(connection, draft_id)
    _reorder_components(connection, "record_draft_components", "draft_id", draft_id, payload)
    connection.execute("UPDATE record_drafts SET date_updated = CURRENT_TIMESTAMP WHERE id = %s", (draft_id,))
    return Response(status_code=204)


@app.delete("/api/v1/record-drafts/{draft_id}/components/{component_id}", status_code=204, tags=["record drafts"])
@operation_policy("resource_scoped", "record.create")
def delete_record_draft_component(draft_id: int, component_id: int, connection: Connection = Depends(get_connection, scope="function")):
    _open_draft(connection, draft_id, lock=True)
    messaging_capture.protect_components(connection, draft_id)
    deleted = connection.execute(
        "DELETE FROM record_draft_components WHERE id = %s AND draft_id = %s RETURNING id",
        (component_id, draft_id),
    ).fetchone()
    if deleted is None:
        raise HTTPException(status_code=404, detail="record draft component not found")
    rows = connection.execute(
        "SELECT id FROM record_draft_components WHERE draft_id = %s ORDER BY component_order", (draft_id,)
    ).fetchall()
    connection.execute("SET CONSTRAINTS ALL DEFERRED")
    for position, row in enumerate(rows, 1):
        connection.execute("UPDATE record_draft_components SET component_order = %s WHERE id = %s", (position, row["id"]))
    connection.execute("UPDATE record_drafts SET date_updated = CURRENT_TIMESTAMP WHERE id = %s", (draft_id,))
    return Response(status_code=204)


@app.post("/api/v1/record-drafts/{draft_id}/commit", response_model=RecordRead, status_code=201, tags=["record drafts"])
@operation_policy("resource_scoped", "record.create", "aggregation.add_record",
                  conditional_resource_authorization={"type_access": "Use selected record type and parent aggregation type at commit"})
def commit_record_draft(
    draft_id: int, request: Request, raw: JsonSource, submission_key: CreationKey,
    metadata: TypeAssignment | None = None, creator_acl_role_id: int | None = None,
    connection: Connection = Depends(get_connection, scope="function"),
):
    acquire_continuity_shared_lock(connection)
    require_global(connection,"record.create")
    submission=creation_requests.begin(connection,submission_key,"record_draft.commit",raw,
        route={"draft_id":draft_id,"creator_acl_role_id":creator_acl_role_id})
    creation_requests.track(request,submission)
    earlier=creation_requests.replay(connection,submission)
    if earlier is not None:
        return earlier
    record=_finish_record_draft(draft_id,request,raw,submission,metadata,creator_acl_role_id,connection)
    creation_requests.finished(request)
    return record


def _finish_record_draft(draft_id,request,raw,submission,metadata,creator_acl_role_id,connection,*,prepared_record_id=None):
    draft = _open_draft(connection, draft_id, lock=True)
    request.state.message_capture = messaging_capture.capture_draft(connection, draft_id) is not None
    capture = messaging_capture.prepare(connection, draft)
    missing = [name for name in ("aggregation_id", "medium") if not draft.get(name)]
    if missing:
        raise HTTPException(status_code=422, detail=f"draft is missing required fields: {', '.join(missing)}")
    security_level_id = draft["security_level_id"]
    if security_level_id is None:
        security_level_id = connection.execute(
            "SELECT id FROM security_levels ORDER BY level_number,id LIMIT 1"
        ).fetchone()["id"]
    require_resource_operation(
        connection, "aggregation", draft["aggregation_id"],
        "record.create", "aggregation.add_record",
    )
    parent = connection.execute(
        "SELECT id,medium FROM aggregations WHERE id=%s FOR UPDATE", (draft["aggregation_id"],),
    ).fetchone()
    medium = _resolved_record_medium(parent, draft.get("medium"))
    selected_role = _select_creator_role(
        connection, creator_acl_role_id, draft["aggregation_id"],
    )
    require_clearance_for_level(connection, security_level_id)
    connection.execute(
        "SELECT set_config('app.creator_acl_role_id',%s,true),set_config('app.event_metadata',%s,true)",
        (str(selected_role["role_id"]), json.dumps({
            "workflow": "message_capture" if capture else "record_creation",
            "creator_acl_role_id": selected_role["role_id"],
            "creator_acl_role_code": selected_role["role_code"],
            "creator_org_unit_id": selected_role["org_unit_id"],
        })),
    )
    components = connection.execute(
        "SELECT * FROM record_draft_components WHERE draft_id = %s ORDER BY component_order FOR UPDATE", (draft_id,)
    ).fetchall()
    if medium == "physical" and components:
        raise HTTPException(status_code=409, detail={
            "code": "physical_record_disallows_digital_components",
            "message": "This is a physical record. Digital files cannot be added.",
        })
    incomplete = [item["file_name"] for item in components if item["content_status"] != "available"]
    if incomplete:
        raise HTTPException(status_code=409, detail="all draft component uploads must be complete")
    type_id=metadata.type_id if metadata else None
    typed_metadata.authorize_creation(connection,"record",type_id,security_level_id)
    batch=CreationBatch(connection,"record",type_id,lambda:generation_context(connection,
        parent_id=draft["aggregation_id"],classification_id=None,
        owner_org_unit_id=selected_role["org_unit_id"],role_id=selected_role["role_id"]))
    item=batch.add({
        "type_id": type_id,
        "aggregation_id": draft["aggregation_id"], "record_number": draft["record_number"],
        "title": draft["title"], "description": draft["description"],
        "date_originated": draft["date_originated"],
        "security_level_id": security_level_id,
        "medium": medium,
        "is_vital": draft["is_vital"],
        "date_of_next_review": draft["date_of_next_review"],
    },typed_metadata.creation_defaults(connection,"record",type_id,raw),intent=draft["generation_intent"])
    if prepared_record_id is not None:
        item.values["id"]=prepared_record_id
    prepared_values=None
    if capture:
        candidates=batch.preview()[0]
        number=candidates.get("record_number",item.values["record_number"])
        if not number:
            raise CodeGenerationError("code_generator_required_value",field="record_number")
        # This reserves only the ordinary internal row ID, never a business
        # serial. Slow PDF conversion finishes before any counter row is locked.
        if "id" not in item.values:
            item.values["id"]=connection.execute("SELECT nextval(pg_get_serial_sequence('records','id')) AS id").fetchone()["id"]
        messaging_capture.finalize_staging(connection,draft,{"id":item.values["id"],"record_number":number},capture)
        components = connection.execute("SELECT * FROM record_draft_components WHERE draft_id=%s ORDER BY component_order FOR UPDATE", (draft_id,)).fetchall()
        prepared_values=[{"record_number":number}] if "record_number" in candidates else None

    def store(index,item,prepared):
        record=create_row(connection,"records",item.values)
        committed_components=[]
        for staged in components:
            component = create_row(connection, "digital_components", {
                "record_id": record["id"], "component_order": staged["component_order"],
                "file_name": staged["file_name"], "date_originated": staged["date_originated"],
                "mime_type": staged["mime_type"], "size_in_bytes": staged["size_in_bytes"],
                "checksum_algo": staged["checksum_algo"], "checksum_value": staged["checksum_value"],
                "storage_backend": "postgresql", "content_status": "available",
            })
            committed_components.append(component["id"])
            configured_storage().promote_draft(connection, staged["id"], component["id"])
            _append_content_event(connection, component["id"], "CONTENT_UPLOADED", {
                "file_name": component["file_name"], "mime_type": component["mime_type"],
                "size_in_bytes": component["size_in_bytes"], "checksum_algo": component["checksum_algo"],
                "checksum_value": component["checksum_value"], "record_creation": True,
                "workflow": "message_capture" if capture else "record_creation",
            })
        return typed_metadata.finish_metadata(connection,"record",record,prepared),committed_components

    record,committed_components=persist_batch(connection,batch,type_id,store,prepared_values=prepared_values)[0]
    # Capture history's existing same-transaction guard uses the outer xid.
    # Write it after the allocation retry savepoint has been released, while
    # keeping history, the draft deletion and every creation write atomic.
    if capture:
        messaging_capture.persist(connection,draft,record,capture,committed_components)
    connection.execute("DELETE FROM record_drafts WHERE id = %s", (draft_id,))
    creation_requests.complete(connection,submission,"record",[record],record)
    return record


@app.post("/api/v1/record-drafts/{draft_id}/commit-placement-correction", response_model=RecordRead, status_code=201, tags=["record drafts"])
@operation_policy("resource_scoped", "record.create", "aggregation.add_record",
                  conditional_resource_authorization={"type_access": "Use selected record type and destination aggregation type at commit"})
def commit_record_draft_placement_correction(
    draft_id: int,
    request: Request, raw: JsonSource, submission_key: CreationKey, metadata: TypeAssignment | None = None,
    creator_acl_role_id: int | None = None,
    connection: Connection = Depends(get_connection, scope="function"),
):
    acquire_continuity_shared_lock(connection)
    require_global(connection,"record.create")
    submission=creation_requests.begin(connection,submission_key,"record_draft.commit-placement-correction",raw,
        route={"draft_id":draft_id,"creator_acl_role_id":creator_acl_role_id})
    creation_requests.track(request,submission)
    earlier=creation_requests.replay(connection,submission)
    if earlier is not None:
        return earlier
    draft = _open_draft(connection, draft_id, lock=True)
    messaging_capture.protect_components(connection, draft_id)
    if not draft.get("aggregation_id"):
        raise HTTPException(status_code=422, detail="draft destination is required")
    security_level_id = draft["security_level_id"]
    if security_level_id is None:
        security_level_id = connection.execute(
            "SELECT id FROM security_levels ORDER BY level_number,id LIMIT 1"
        ).fetchone()["id"]
    reason = decode_change_reason(request.headers.get("X-Change-Reason", "")).strip()
    if not reason:
        raise HTTPException(status_code=422, detail="X-Change-Reason is required")
    destination = require_closed_placement_correction(
        connection, draft["aggregation_id"], security_level_id, "record.create",
    )
    closure = _effective_closure(connection, destination["id"])
    if closure is None:
        raise HTTPException(status_code=409, detail="destination is not effectively closed; use the ordinary commit operation")
    basis = _governance_basis(connection, [security_level_id, destination["security_level_id"]])
    connection.execute(
        "SELECT set_config('app.closed_record_placement_correction','authorized',true), set_config('app.change_reason',%s,true)",
        (reason,),
    )
    prepared_record_id=connection.execute("SELECT begin_closed_record_creation(%s,%s) AS id",
        (destination["id"],security_level_id)).fetchone()["id"]
    record = _finish_record_draft(draft_id,request,raw,submission,metadata,creator_acl_role_id,connection,
        prepared_record_id=prepared_record_id)
    connection.execute(
        "SELECT append_domain_event('record',%s,'CLOSED_AGGREGATION_RECORD_CORRECTED',%s::jsonb,%s)",
        (record["id"], Jsonb({
            "source_aggregation_id": None,
            "destination_aggregation_id": destination["id"],
            "effective_closure_aggregation_id": closure["id"],
            "effective_closure_date": closure["date_closed"].isoformat(),
            "closure_date_unchanged": True,
            "authorization_basis": "information_governance",
            "governance_roles": basis,
        }), reason),
    )
    creation_requests.finished(request)
    return record


@app.post(
    "/api/v1/digital-components",
    response_model=DigitalComponentRead,
    status_code=status.HTTP_201_CREATED,
    tags=["digital components"],
    deprecated=True,
    summary="Create digital-component metadata (deprecated)",
    description=(
        "Deprecated: this operation creates metadata only and does not upload or "
        "verify file content. Use `POST "
        "/api/v1/records/{record_id}/digital-components/upload` to create a usable "
        "digital component with its metadata and stored content."
    ),
)
@operation_policy("resource_scoped", "record.component.add", "record.component.add")
def create_digital_component(
    payload: DigitalComponentCreate,
    connection: Connection = Depends(get_connection, scope="function"),
):
    require_resource_operation(connection, "record", payload.record_id,
                               "record.component.add", "record.component.add")
    _require_record_accepts_components(connection, payload.record_id)
    return create_row(connection, "digital_components", payload.model_dump())


@app.get(
    "/api/v1/digital-components",
    response_model=list[DigitalComponentRead],
    tags=["digital components"],
)
@operation_policy("resource_scoped", "record.view", "record.component.list")
def list_digital_components(
    record_id: int | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    connection: Connection = Depends(get_connection, scope="function"),
):
    return list_rows(
        connection,
        "digital_components",
        limit=limit,
        offset=offset,
        filters={"record_id": record_id},
        order_by=("record_id", "component_order"),
    )


@app.post(
    "/api/v1/digital-components/search",
    response_model=None,
    tags=["digital components"],
)
@operation_policy("resource_scoped", "record.view", "record.component.list")
def search_digital_components(
    payload: SearchRequest,
    connection: Connection = Depends(get_connection, scope="function"),
):
    return search_rows(connection, "digital_components", payload, endpoint="/api/v1/digital-components/search")


@app.get(
    "/api/v1/records/{record_id}/digital-components/previewable",
    response_model=SearchResponse[DigitalComponentRead],
    tags=["digital components"],
)
@operation_policy("resource_scoped", "record.component.view", "record.component.view")
def list_previewable_components(
    record_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    selected_component_id: int | None = Query(default=None, gt=0),
    connection: Connection = Depends(get_consistent_connection, scope="function"),
):
    return previewable_component_page(
        connection, record_id, limit=limit, offset=offset,
        selected_component_id=selected_component_id,
    )


@app.get(
    "/api/v1/digital-components/{component_id}",
    response_model=DigitalComponentRead,
    tags=["digital components"],
)
@operation_policy("resource_scoped", "record.view", "record.component.list")
def get_digital_component(component_id: int, connection: Connection = Depends(get_connection, scope="function")):
    return get_or_404(connection, "digital_components", component_id)


@app.patch(
    "/api/v1/digital-components/{component_id}",
    response_model=DigitalComponentRead,
    tags=["digital components"],
)
@operation_policy("resource_scoped", "record.component.replace", "record.component.replace")
def update_digital_component(
    component_id: int,
    payload: DigitalComponentUpdate,
    version: int = Depends(expected_version),
    connection: Connection = Depends(get_connection, scope="function"),
):
    component, _ = require_component_operation(
        connection, component_id, "record.component.replace", "record.component.replace")
    if "record_id" in payload.model_fields_set and payload.record_id != component["record_id"]:
        raise HTTPException(status_code=422, detail="moving digital components between records is not supported")
    return update_row(
        connection,
        "digital_components",
        component_id,
        payload.model_dump(exclude_unset=True),
        version,
    )


@app.delete(
    "/api/v1/digital-components/{component_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["digital components"],
)
@operation_policy("resource_scoped", "record.component.remove", "record.component.remove")
def delete_digital_component(
    component_id: int,
    version: int = Depends(expected_version),
    connection: Connection = Depends(get_connection, scope="function"),
):
    component, _ = require_component_operation(
        connection, component_id, "record.component.remove", "record.component.remove")
    delete_row(connection, "digital_components", component_id, version)
    remaining = connection.execute(
        "SELECT id FROM digital_components WHERE record_id = %s ORDER BY component_order",
        (component["record_id"],),
    ).fetchall()
    connection.execute("SET CONSTRAINTS ALL DEFERRED")
    for position, row in enumerate(remaining, 1):
        connection.execute(
            "UPDATE digital_components SET component_order = %s WHERE id = %s",
            (position, row["id"]),
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.put(
    "/api/v1/records/{record_id}/digital-components/order",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["digital components"],
)
@operation_policy("resource_scoped", "record.component.reorder", "record.component.reorder")
def reorder_digital_components(
    record_id: int,
    payload: ComponentReorderRequest,
    connection: Connection = Depends(get_connection, scope="function"),
):
    require_resource_operation(connection, "record", record_id,
                               "record.component.reorder", "record.component.reorder")
    _reorder_components(connection, "digital_components", "record_id", record_id, payload)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post(
    "/api/v1/records/{record_id}/digital-components/{component_id}/move",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["digital components"],
)
@operation_policy("resource_scoped", "record.component.reorder", "record.component.reorder")
def move_digital_component(
    record_id: int,
    component_id: int,
    payload: ComponentMoveRequest,
    connection: Connection = Depends(get_connection, scope="function"),
):
    """Move one component by one position without downloading the full list."""
    require_resource_operation(
        connection, "record", record_id,
        "record.component.reorder", "record.component.reorder",
    )
    rows = list(connection.execute(
        """SELECT id,component_order FROM digital_components
            WHERE record_id=%s ORDER BY component_order,id FOR UPDATE""",
        (record_id,),
    ).fetchall())
    index = next((position for position, row in enumerate(rows) if row["id"] == component_id), None)
    if index is None:
        raise HTTPException(status_code=404, detail="digital component not found")
    target_index = index + payload.direction
    if target_index < 0 or target_index >= len(rows):
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    current = rows[index]
    target = rows[target_index]
    connection.execute("SET CONSTRAINTS ALL DEFERRED")
    connection.execute(
        "UPDATE digital_components SET component_order=%s WHERE id=%s",
        (target["component_order"], current["id"]),
    )
    connection.execute(
        "UPDATE digital_components SET component_order=%s WHERE id=%s",
        (current["component_order"], target["id"]),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _append_content_event(
    connection: Connection,
    component_id: int,
    operation: str,
    metadata: dict,
) -> None:
    connection.execute(
        "SELECT append_domain_event(%s, %s, %s, %s)",
        ("digital_component", component_id, operation, Jsonb(metadata)),
    )


def _audit_rendition(connection, component, request, method, mime):
    facts = {"rendition_mime_type": mime, "rendering_method": method,
             "original_checksum": component["checksum_value"]}
    opening = "x-wathiq-open-pdf" in request.headers
    receipt = request.headers.get("x-wathiq-preview-event")
    if opening or receipt is not None:
        # The open request's indexed audit ID is a receipt, never an access grant.
        # Authorization locks serialize duplicate opens, including a retried HEAD.
        try:
            identity = UUID(request_id_context.get() if opening else receipt)
        except (TypeError, ValueError):
            raise HTTPException(403, detail="invalid PDF preview")
        principal = request.state.principal
        if connection.execute(
            """SELECT 1 FROM event_history WHERE request_id=%s AND entity_type='digital_component'
               AND entity_id=%s AND actor_user_id=%s AND operation='CONTENT_VIEWED'
               AND metadata->>'preview_session'=%s AND metadata->>'content_set_id'=%s""",
            (identity, component["id"], principal.user_id, str(principal.session_id),
             str(component["active_content_set_id"])),
        ).fetchone():
            return
        if not opening:
            raise HTTPException(412, detail="PDF preview is no longer current")
        facts.update(preview_session=principal.session_id, content_set_id=component["active_content_set_id"])
    _append_content_event(connection, component["id"], "CONTENT_VIEWED", facts)


def _content_range(value: str | None, total: int) -> tuple[int, int, int]:
    """Return an inclusive-exclusive byte interval and HTTP response status."""
    if value is None:
        return 0, total, 200
    if not value.startswith("bytes=") or "," in value:
        raise HTTPException(
            status_code=416, detail="invalid or multiple byte ranges are not supported",
            headers={"Content-Range": f"bytes */{total}"},
        )
    specification = value[6:].strip()
    try:
        first, last = specification.split("-", 1)
        if not first:
            suffix = int(last)
            if suffix <= 0 or total == 0:
                raise ValueError
            start = max(0, total - suffix)
            end = total
        else:
            start = int(first)
            end = total if not last else min(total, int(last) + 1)
            if start < 0 or start >= total or end <= start:
                raise ValueError
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=416, detail="requested byte range is not satisfiable",
            headers={"Content-Range": f"bytes */{total}"},
        )
    return start, end, 206


@app.post(
    "/api/v1/records/{record_id}/digital-components/upload",
    response_model=DigitalComponentRead,
    status_code=status.HTTP_201_CREATED,
    tags=["digital component content"],
)
@operation_policy("resource_scoped", "record.component.add", "record.component.add")
def upload_digital_component(
    record_id: int,
    file: UploadFile = File(...),
    component_order: int = Form(..., gt=0),
    date_originated: datetime | None = Form(default=None),
    connection: Connection = Depends(get_connection, scope="function"),
):
    require_resource_operation(connection, "record", record_id,
                               "record.component.add", "record.component.add")
    _require_record_accepts_components(connection, record_id)
    return _store_uploaded_component(connection, record_id, file, component_order,
                                     settings_cache.for_connection(connection), date_originated)


def _store_uploaded_component(
    connection: Connection, record_id: int, file: UploadFile | GovernedUpload, component_order: int,
    content_settings, date_originated: datetime | None = None, *, record_creation: bool = False,
) -> dict:
    governed=isinstance(file,GovernedUpload)
    inspected = file if governed else inspect_upload(file, content_settings)
    mime_type = file.mime_type if governed else file.content_type or "application/octet-stream"
    file_name = file.file_name if governed else file.filename or "unnamed"
    component = create_row(
        connection,
        "digital_components",
        {
            "record_id": record_id,
            "component_order": component_order,
            "file_name": file_name,
            "date_originated": date_originated,
            "mime_type": mime_type,
            "size_in_bytes": inspected.size_in_bytes,
            "checksum_algo": "sha256",
            "checksum_value": inspected.checksum_value,
            "storage_backend": "postgresql",
            "content_status": "available",
        },
    )
    if governed:
        configured_storage().promote_draft(connection,file.component_id,component["id"])
        uploaded=file
    else:
        uploaded = configured_storage().store_upload(connection, component["id"], file, settings=content_settings)
    # Creation has already authorized the parent and creator role, just as
    # draft commit does. It must not additionally require component-read
    # privileges merely to construct an internal upload audit event.
    if not record_creation:
        component = get_or_404(connection, "digital_components", component["id"])
    _append_content_event(
        connection,
        component["id"],
        "CONTENT_UPLOADED",
        {"file_name": component["file_name"], "mime_type": mime_type,
         "size_in_bytes": uploaded.size_in_bytes, "checksum_algo": "sha256",
         "checksum_value": uploaded.checksum_value,
         **({"record_creation": True} if record_creation else {})},
    )
    return component


@app.post("/api/v1/aggregations/{aggregation_id}/records/file-drop", status_code=201, tags=["records"])
@operation_policy("resource_scoped", "record.create", "aggregation.add_record",
                  conditional_resource_authorization={"type_access": "Use selected record type and parent aggregation type for every record"})
def create_records_from_file_drop(
    aggregation_id: int,
    submission_key: CreationKey,
    request:Request,
    files: list[UploadFile] = File(..., min_length=1),
    separate_records: bool = Form(...),
    creator_acl_role_id: int | None = Form(None),
    title: str | None = Form(None),
    description: str | None = Form(None),
    type_id: int | None = Form(None, gt=0),
    field_values: str | None = Form(None),
    record_field_values: str | None = Form(None),
    connection: Connection = Depends(get_connection, scope="function"),
) -> dict[str, int]:
    acquire_continuity_shared_lock(connection)
    require_global(connection,"record.create")
    if any(not (file.filename or "").strip() or "\x00" in file.filename for file in files):
        raise HTTPException(422,detail={"code":"aggregation_file_drop_invalid_filename","message_key":"aggregation_file_drop.invalid_filename"})
    settings=settings_cache.for_connection(connection)
    inspected=[inspect_upload(file,settings) for file in files]
    raw=connection.execute("""SELECT (jsonb_build_object('separate_records',%s::boolean,'title',%s::text,
        'creator_acl_role_id',%s::bigint,'type_id',%s::bigint,'field_values',%s::jsonb,
        'record_field_values',%s::jsonb) || jsonb_strip_nulls(jsonb_build_object('description',%s::text)))::text AS raw""",
        (separate_records,title,creator_acl_role_id,type_id,field_values,record_field_values,description)).fetchone()["raw"]
    fingerprints=[{"file_name":file.filename,"mime_type":file.content_type or "application/octet-stream",
        "size_in_bytes":info.size_in_bytes,"checksum_value":info.checksum_value} for file,info in zip(files,inspected,strict=True)]
    submission=creation_requests.begin(connection,submission_key,"record.file_drop",raw,
        route={"aggregation_id":aggregation_id},files=fingerprints)
    creation_requests.track(request,submission)
    earlier=creation_requests.replay(connection,submission)
    if earlier is not None:
        return earlier
    # Keep the existing parent/owner/medium and type checks. Upload receipt and
    # validation finish before any generator counter is locked.
    parent=require_resource_operation(connection,"aggregation",aggregation_id,"record.create","aggregation.add_record")
    if parent["medium"]=="physical":
        raise HTTPException(409,detail={"code":"aggregation_file_drop_physical","message_key":"aggregation_file_drop.physical"})
    selected_role=_select_creator_role(connection,creator_acl_role_id,aggregation_id)
    level_id=connection.execute("SELECT lowest_security_level_id() AS id").fetchone()["id"]
    require_clearance_for_level(connection,level_id)
    typed_metadata.authorize_creation(connection,"record",type_id,level_id)
    combined=not separate_records and len(files)>1
    count=len(files) if separate_records else 1
    if record_field_values is not None:
        if not separate_records or type_id is None or field_values is not None:
            raise HTTPException(422,detail="Per-record fields require separate typed records")
        try:
            values=json.loads(record_field_values,parse_float=str)
        except ValueError as error:
            raise HTTPException(422,detail="Invalid per-record field values") from error
        if not isinstance(values,list) or len(values)!=len(files) or not all(isinstance(value,dict) for value in values):
            raise HTTPException(422,detail="Supply one field map for each file")
        rows=connection.execute("""SELECT jsonb_build_object('field_values',value)::text AS body
            FROM jsonb_array_elements(%s::jsonb) WITH ORDINALITY ORDER BY ordinality""",(record_field_values,)).fetchall()
        raws=[row["body"] for row in rows]
    else:
        common=connection.execute("SELECT jsonb_build_object('field_values',coalesce(%s::jsonb,'{}'::jsonb))::text AS body",(field_values,)).fetchone()["body"]
        raws=[common]*count
    batch=CreationBatch(connection,"record",type_id,lambda:generation_context(connection,
        parent_id=aggregation_id,classification_id=None,owner_org_unit_id=selected_role["org_unit_id"],role_id=selected_role["role_id"]))
    generates_title = any(definition.primary_field == "title" for definition in batch.definitions)
    supplied_title = title.strip() if title and (combined or len(files) == 1) else None
    if combined and is_blank_text(supplied_title) and not generates_title:
        raise RequestValidationError([{"type":"missing","loc":("body","title"),"msg":"Field required","input":None}])
    with ExitStack() as staging:
        staged_files=[]
        for file,info in zip(files,inspected,strict=True):
            uploaded=staging.enter_context(stage_governed_upload(file,settings))
            if uploaded.size_in_bytes!=info.size_in_bytes or uploaded.checksum_value!=info.checksum_value:
                raise HTTPException(409,detail="upload changed while staging")
            # Retain the file-drop contract's original filename. The reused
            # staging helper sanitizes names for its separate document flows.
            staged_files.append(replace(uploaded,file_name=file.filename))
        configured=any(definition.primary_field=="record_number" for definition in batch.definitions)
        numbers=[None]*count if configured else next_numbers(connection,"records",parent["aggregation_number"]+".0",count=count)
        if len(numbers)!=count:
            raise HTTPException(409,detail={"code":"aggregation_file_drop_number_unavailable","message_key":"aggregation_file_drop.number_unavailable"})
        groups=[[file] for file in staged_files] if separate_records else [staged_files]
        for index,(number,group) in enumerate(zip(numbers,groups,strict=True)):
            record_title = supplied_title
            if not combined and not generates_title and not record_title:
                record_title = group[0].file_name
            primary={"aggregation_id":aggregation_id,"type_id":type_id,"record_number":number,
                "title":record_title, "description":description,
                "security_level_id":level_id,"medium":"digital"}
            batch.add(primary,typed_metadata.creation_defaults(connection,"record",type_id,raws[index]))
        _set_record_creator(connection,selected_role)

        def store(index,item,prepared):
            record=create_row(connection,"records",item.values)
            typed_metadata.finish_metadata(connection,"record",record,prepared)
            for order,file in enumerate(groups[index],1):
                _store_uploaded_component(connection,record["id"],file,order,settings,record_creation=True)
            return record

        records=persist_batch(connection,batch,type_id,store)
        result={"count":count}
        creation_requests.complete(connection,submission,"record",records,result)
    creation_requests.finished(request)
    return result


@app.head(
    "/api/v1/digital-components/{component_id}/content",
    include_in_schema=False,
)
@app.get(
    "/api/v1/digital-components/{component_id}/content",
    tags=["digital component content"],
)
@operation_policy("resource_scoped", "record.component.download", "record.component.download")
def download_digital_component_content(
    component_id: int,
    request: Request,
    connection: Connection = Depends(get_connection, scope="function"),
):
    component, _ = require_component_operation(
        connection, component_id, "record.component.download", "record.component.download")
    storage = configured_storage()
    location = storage.location(connection, component_id)
    if location is None:
        raise HTTPException(status_code=404, detail="digital component content not found")
    _append_content_event(connection, component_id, "CONTENT_DOWNLOADED", {
        "size_in_bytes": component["size_in_bytes"],
        "checksum_algo": component["checksum_algo"],
        "checksum_value": component["checksum_value"],
    })
    encoded_name = quote(component["file_name"], safe="")
    start, end, response_status = _content_range(request.headers.get("range"), location.size_in_bytes)
    length = end - start
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
        "Content-Length": str(length),
        "Accept-Ranges": "bytes",
        "ETag": f'"sha256-{component["checksum_value"]}"',
    }
    if response_status == 206:
        headers["Content-Range"] = f"bytes {start}-{end - 1}/{location.size_in_bytes}"
    if request.method == "HEAD":
        return Response(status_code=response_status, media_type=component["mime_type"], headers=headers)
    return StreamingResponse(
        storage.iter_content(location, start, end),
        status_code=response_status,
        media_type=component["mime_type"],
        headers=headers,
    )


from .processing_copies import protect_response


@protect_response
def _component_rendition_response(
    component: dict, request: Request, connection: Connection, *, _temporary_root=None,
):
    return _rendition_response(component, request, connection, _temporary_root=_temporary_root)


def _rendition_response(
    component: dict, request: Request, connection: Connection, *, draft=False, _temporary_root=None,
):
    """Shared safe PDF/native rendering; draft previews do not create record events."""
    storage = configured_storage()
    component_id = component["id"]
    if draft:
        size = component['size_in_bytes']
        read_content = lambda: storage.read_draft(connection, component_id)
    else:
        location = storage.location(connection, component_id)
        if location is None:
            raise HTTPException(status_code=404, detail="digital component content not found")
        size = location.size_in_bytes
        read_content = lambda: storage.read(connection, component_id)

    mime_type = component["mime_type"].lower()
    native_preview = native_preview_kind(mime_type) is not None
    original_pdf = mime_type == "application/pdf" and not request.url.path.endswith("/print-rendition")
    opening = "x-wathiq-open-pdf" in request.headers
    preview_event = request.headers.get("x-wathiq-preview-event")
    converted_id = request.headers.get("x-wathiq-converted-pdf")
    if converted_id is not None or request.method == "DELETE":
        if original_pdf or native_preview or request.url.path.endswith("/print-rendition"):
            raise HTTPException(412, detail="converted PDF required")
        if not draft and location.content_set_id != component["active_content_set_id"]:
            raise HTTPException(412, detail="PDF version changed")
        return _converted_rendition_response(
            connection, request, component, storage, size, draft, _temporary_root,
            converted_previews.open_id(converted_id), opening,
        )
    etag = f'"sha256-{component["checksum_value"]}"'
    if opening or preview_event is not None or "if-match" in request.headers:
        if not original_pdf or (opening and request.method != "HEAD"):
            raise HTTPException(412, detail="original PDF required")
        if request.headers.get("if-match", etag) != etag:
            raise HTTPException(412, detail="PDF version changed")
    if original_pdf and not draft and location.content_set_id != component["active_content_set_id"]:
        raise HTTPException(412, detail="PDF version changed")
    if native_preview or mime_type == "application/pdf":
        rendered_mime = mime_type if native_preview else "application/pdf"
        encoded_name = quote(component["file_name"], safe="")
        start, end, response_status = _content_range(request.headers.get("range"), size)
        headers = {
            "Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}",
            "Content-Length": str(end - start),
            "Accept-Ranges": "bytes",
            "ETag": etag,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox",
        }
        if response_status == 206:
            headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
        if not draft:
            _audit_rendition(connection, component, request, "browser-native" if native_preview else "original", rendered_mime)
        if request.method == "HEAD":
            return Response(status_code=response_status, media_type=rendered_mime, headers=headers)
        if original_pdf:
            chunks = storage.pdf_chunks(
                connection, component_id if draft else location.content_set_id, start, end, draft=draft,
            )
            return StreamingResponse(chunks, status_code=response_status, media_type=rendered_mime, headers=headers)
        # Print and native media still use the buffered transport. Finish the database read before the response is
        # sent so an interrupted browser request cannot strand a server-side
        # cursor, poison its pooled connection, or terminate a fixed-length
        # response early.
        content = read_content()
        if content is None:
            raise HTTPException(status_code=404, detail="digital component content not found")
        if len(content) != size:
            raise HTTPException(status_code=500, detail="digital component content size mismatch")
        return Response(
            content=content[start:end], status_code=response_status,
            media_type=rendered_mime, headers=headers,
        )
    content_settings = settings_cache.for_connection(connection)
    maximum_source = content_settings["MAX_RENDITION_SIZE_BYTES"]
    if size > maximum_source:
        raise HTTPException(status_code=413, detail="source document exceeds the configured rendition size limit")
    content = read_content()
    if content is None:
        raise HTTPException(status_code=404, detail="digital component content not found")
    try:
        rendition, method = pdf_rendition(content, component["file_name"], mime_type, settings=content_settings,temporary_root=_temporary_root)
    except UnsupportedPreview as error:
        raise HTTPException(status_code=415, detail=str(error)) from error
    except ConversionUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if not draft:
        _append_content_event(connection, component_id, "CONTENT_VIEWED", {
            "rendition_mime_type": "application/pdf", "rendering_method": method,
            "original_checksum": component["checksum_value"],
        })
    encoded_name = quote(f"{component['file_name']}.pdf", safe="")
    return StreamingResponse(
        BytesIO(rendition),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox",
        },
    )


def _converted_rendition_response(connection, request, component, storage, size, draft, root, identity, opening):
    session = request.state.principal.session_id
    reuse = request.headers.get("x-wathiq-open-pdf") == "reuse"
    if opening:
        if request.method != "HEAD" or (not reuse and str(identity) != request_id_context.get()):
            raise HTTPException(412, detail="invalid converted preview open")
        # Serialize network retries even across API replicas. An open ID is private to one login.
        if not reuse:
            connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(identity),))
    row = converted_previews.find(connection, identity, session, component, draft)
    if row is None:
        if reuse or not opening or connection.execute(
            "SELECT 1 FROM preview_renditions WHERE open_id=%s", (identity,)
        ).fetchone():
            raise HTTPException(412, detail="converted preview is no longer current")
        settings = settings_cache.for_connection(connection)
        if size > settings["MAX_RENDITION_SIZE_BYTES"]:
            raise HTTPException(413, detail="source document exceeds the configured rendition size limit")
        converted_previews.cleanup_expired(connection)
        owner = component["id"] if draft else component["active_content_set_id"]
        chunks = storage.pdf_chunks(connection, owner, 0, size, draft=draft, in_transaction=True)
        row = converted_previews.prepare(connection, identity, session, component, draft, chunks, size, settings, root)
    etag = f'"sha256-{row["checksum"]}"'
    if not opening and request.headers.get("if-match") != etag:
        raise HTTPException(412, detail="PDF version changed")
    if request.method == "DELETE":
        connection.execute("DELETE FROM preview_renditions WHERE open_id=%s", (identity,))
        return Response(status_code=204)
    if opening and not draft:
        _audit_rendition(connection, component, request, row["rendering_method"], "application/pdf")
    total = row["size_in_bytes"]
    start, end, code = _content_range(request.headers.get("range"), total)
    name = quote(component["file_name"] + ".pdf", safe="")
    headers = {"Content-Disposition": f"inline; filename*=UTF-8''{name}",
               "Content-Length": str(end - start), "Accept-Ranges": "bytes", "ETag": etag,
               "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
               "Content-Security-Policy": "sandbox"}
    if code == 206:
        headers["Content-Range"] = f"bytes {start}-{end - 1}/{total}"
    if request.method == "HEAD":
        return Response(status_code=code, media_type="application/pdf", headers=headers)
    return StreamingResponse(converted_previews.read_range(identity, start, end),
                             status_code=code, media_type="application/pdf", headers=headers)


@app.delete("/api/v1/digital-components/{component_id}/rendition", status_code=204, tags=["digital component content"])
@app.head(
    "/api/v1/digital-components/{component_id}/rendition",
    include_in_schema=False,
)
@app.get(
    "/api/v1/digital-components/{component_id}/rendition",
    tags=["digital component content"],
)
@operation_policy("resource_scoped", "record.component.view", "record.component.view")
def view_digital_component_rendition(
    component_id: int,
    request: Request,
    connection: Connection = Depends(get_connection, scope="function"),
):
    connection.execute("SELECT pg_advisory_xact_lock(7357,1)")
    component, _ = require_component_operation(
        connection, component_id, "record.component.view", "record.component.view")
    if request.method == "DELETE" or (request.method == "HEAD" and (
        component["mime_type"].lower() == "application/pdf" or (
            "x-wathiq-converted-pdf" in request.headers and request.headers.get("x-wathiq-open-pdf") in (None, "reuse")
        )
    )):
        return _rendition_response(component, request, connection)
    return _component_rendition_response(component, request, connection)


@app.head(
    "/api/v1/digital-components/{component_id}/print-rendition",
    include_in_schema=False,
)
@app.get(
    "/api/v1/digital-components/{component_id}/print-rendition",
    tags=["digital component content"],
)
@operation_policy("resource_scoped", "record.view", "record.component.list")
def print_digital_component_rendition(
    component_id: int,
    request: Request,
    connection: Connection = Depends(get_connection, scope="function"),
):
    """Return a printable rendition only when the print operation is authorized."""
    connection.execute("SELECT pg_advisory_xact_lock(7357,1)")
    component, _ = require_component_operation(
        connection, component_id, "record.component.print", "record.component.print")
    return _component_rendition_response(component, request, connection)


@app.put(
    "/api/v1/digital-components/{component_id}/content",
    response_model=DigitalComponentRead,
    tags=["digital component content"],
)
@operation_policy("resource_scoped", "record.component.replace", "record.component.replace")
def replace_digital_component_content(
    component_id: int,
    file: UploadFile = File(...),
    version: int = Depends(expected_version),
    connection: Connection = Depends(get_connection, scope="function"),
):
    current, _ = require_component_operation(
        connection, component_id, "record.component.replace", "record.component.replace")
    if current["version"] != version:
        return update_row(connection, "digital_components", component_id, {}, version)
    mime_type = file.content_type or "application/octet-stream"
    content_settings = settings_cache.for_connection(connection)
    inspected = inspect_upload(file, content_settings)
    # Set the new format before storage activates the new content set.
    # A write to content_status would schedule the old set again.
    metadata = {
        "file_name": file.filename or "unnamed",
        "mime_type": mime_type,
        "size_in_bytes": inspected.size_in_bytes,
        "checksum_algo": "sha256",
        "checksum_value": inspected.checksum_value,
        "storage_backend": "postgresql",
        "storage_key": None,
    }
    if current["content_status"] != "available":
        metadata["content_status"] = "available"
    update_row(connection, "digital_components", component_id, metadata, version)
    uploaded = configured_storage().store_upload(connection, component_id, file, settings=content_settings)
    component = get_or_404(connection, "digital_components", component_id)
    _append_content_event(connection, component_id, "CONTENT_REPLACED", {
        "file_name": component["file_name"], "mime_type": mime_type,
        "size_in_bytes": uploaded.size_in_bytes, "checksum_algo": "sha256",
        "checksum_value": uploaded.checksum_value,
    })
    return component


@app.delete(
    "/api/v1/digital-components/{component_id}/content",
    response_model=DigitalComponentRead,
    tags=["digital component content"],
)
@operation_policy("resource_scoped", "record.component.remove", "record.component.remove")
def delete_digital_component_content(
    component_id: int,
    version: int = Depends(expected_version),
    connection: Connection = Depends(get_connection, scope="function"),
):
    require_component_operation(
        connection, component_id, "record.component.remove", "record.component.remove")
    configured_storage().delete(connection, component_id)
    component = update_row(connection, "digital_components", component_id, {
        "content_status": "deleted",
    }, version)
    _append_content_event(connection, component_id, "CONTENT_DELETED", {
        "size_in_bytes": component["size_in_bytes"],
        "checksum_algo": component["checksum_algo"],
        "checksum_value": component["checksum_value"],
    })
    return component


@app.get(
    "/api/v1/event-history",
    response_model=list[EventHistoryRead],
    tags=["event history"],
    dependencies=[Depends(require_audit_view)],
)
def list_event_history(
    request: Request,
    entity_type: str | None = None,
    entity_id: int | None = None,
    operation: str | None = None,
    request_id: UUID | None = None,
    correlation_id: UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    connection: Connection = Depends(get_connection, scope="function"),
):
    rows = list_rows(
        connection,
        "event_history",
        limit=limit,
        offset=offset,
        filters={
            "entity_type": entity_type,
            "entity_id": entity_id,
            "operation": operation,
            "request_id": request_id,
            "correlation_id": correlation_id,
        },
        order_by=("occurred_at", "id"),
        descending=True,
    )

    from .disposition.history_display import enrich_audit_page
    return enrich_audit_page(connection, rows, preferred_language(connection, request))


@app.post(
    "/api/v1/event-history/search",
    response_model=None,
    tags=["event history"],
    dependencies=[Depends(require_audit_view)],
)
def search_event_history(
    request: Request,    payload: SearchRequest,
    connection: Connection = Depends(get_connection, scope="function"),
):
    from .disposition.history_display import enrich_audit_page
    result = search_rows(connection, "event_history", payload, endpoint="/api/v1/event-history/search")
    enrich_audit_page(connection, result["items"], preferred_language(connection, request))
    return result


@app.get(
    "/api/v1/event-history/operations",
    response_model=list[str],
    tags=["event history"],
    dependencies=[Depends(require_audit_view)],
)
def list_event_history_operations(
    connection: Connection = Depends(get_connection, scope="function"),
):
    """Return every operation represented in the immutable audit history."""
    return _distinct_event_history_values(connection, "operation")


def _distinct_event_history_values(
    connection: Connection, column: str,
) -> list[str]:
    """Return sorted nonblank values for a trusted event-history column."""
    if column not in {"entity_type", "operation", "source", "actor_type"}:
        raise ValueError("unsupported event-history filter column")
    return [
        row[column]
        for row in connection.execute(
            f"""
            SELECT DISTINCT {column}
              FROM event_history
             WHERE {column} IS NOT NULL
               AND btrim({column}) <> ''
             ORDER BY {column}
            """
        ).fetchall()
    ]


@app.get(
    "/api/v1/event-history/filter-options",
    response_model=dict[str, list[str]],
    tags=["event history"],
    dependencies=[Depends(require_audit_view)],
)
def list_event_history_filter_options(
    connection: Connection = Depends(get_connection, scope="function"),
):
    """Return authoritative values for every categorical audit filter."""
    return {
        "entity_types": _distinct_event_history_values(connection, "entity_type"),
        "operations": _distinct_event_history_values(connection, "operation"),
        "sources": _distinct_event_history_values(connection, "source"),
        "actor_types": _distinct_event_history_values(connection, "actor_type"),
    }


@app.get(
    "/api/v1/event-history/actors",
    response_model=None,
    tags=["event history"],
    dependencies=[Depends(require_audit_view)],
)
def list_event_history_actors(
    q: str = Query(..., min_length=2, max_length=128),
    limit: int = Query(25, ge=1, le=25),
    entity_type: str | None = Query(None, max_length=100),
    actor_type: str | None = Query(None, max_length=40),
    connection: Connection = Depends(get_connection, scope="function"),
):
    from .audit_search import actor_suggestions

    return actor_suggestions(connection, q, limit=limit,
                             entity_type=entity_type, actor_type=actor_type)


@app.get(
    "/api/v1/event-history/{event_id}",
    response_model=EventHistoryRead,
    tags=["event history"],
    dependencies=[Depends(require_audit_view)],
)
def get_event_history(event_id: int, request: Request, connection: Connection = Depends(get_connection, scope="function")):
    from .disposition.history_display import enrich_audit_page
    row = get_or_404(connection, "event_history", event_id)
    return enrich_audit_page(connection, [row], preferred_language(connection, request))[0]


def _entity_history(
    connection: Connection,
    entity_type: str,
    entity_id: int,
    limit: int,
    offset: int,
):
    return list_rows(
        connection,
        "event_history",
        limit=limit,
        offset=offset,
        filters={"entity_type": entity_type, "entity_id": entity_id},
        order_by=("occurred_at", "id"),
        descending=True,
    )


@app.get(
    "/api/v1/aggregations/{aggregation_id}/history",
    response_model=list[EventHistoryRead],
    tags=["event history"],
)
@operation_policy("resource_scoped", "audit.view", "aggregation.history.view",
                  conditional_resource_authorization={"type_access": "See current aggregation type and independently qualify for each historical side to read its values"})
def get_aggregation_history(
    aggregation_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    connection: Connection = Depends(get_connection, scope="function"),
):
    live = connection.execute(
        "SELECT 1 FROM aggregations WHERE id=%s AND current_user_can_view_aggregation(id)",
        (aggregation_id,),
    ).fetchone()
    if live is not None:
        require_resource_operation(connection,"aggregation",aggregation_id,"audit.view","aggregation.history.view",lock=False)
        return _entity_history(connection,"aggregation",aggregation_id,limit,offset)
    deleted = connection.execute(
        "SELECT 1 FROM authorized_event_history WHERE entity_type='aggregation' AND entity_id=%s "
        "AND operation='DELETE' AND metadata->>'redacted' IS DISTINCT FROM 'true' AND user_has_global_privilege(current_user_id(),'audit.view')",
        (aggregation_id,),
    ).fetchone()
    if deleted is None:
        raise HTTPException(status_code=404, detail="aggregation not found")
    return _entity_history(connection, "aggregation", aggregation_id, limit, offset)


@app.get(
    "/api/v1/records/{record_id}/history",
    response_model=list[EventHistoryRead],
    tags=["event history"],
)
@operation_policy("resource_scoped", "audit.view", "record.history.view",
                  conditional_resource_authorization={"type_access": "See current record type and independently qualify for each historical side to read its values"})
def get_record_history(
    record_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    connection: Connection = Depends(get_connection, scope="function"),
):
    live = connection.execute(
        "SELECT 1 FROM records WHERE id=%s AND current_user_can_view_record(id)", (record_id,),
    ).fetchone()
    if live is not None:
        require_resource_operation(connection,"record",record_id,"audit.view","record.history.view",lock=False)
        return _entity_history(connection,"record",record_id,limit,offset)
    deleted = connection.execute(
        "SELECT 1 FROM authorized_event_history WHERE entity_type='record' AND entity_id=%s "
        "AND operation='DELETE' AND metadata->>'redacted' IS DISTINCT FROM 'true' AND user_has_global_privilege(current_user_id(),'audit.view')",
        (record_id,),
    ).fetchone()
    if deleted is None:
        raise HTTPException(status_code=404, detail="record not found")
    return _entity_history(connection, "record", record_id, limit, offset)


@app.get(
    "/api/v1/digital-components/{component_id}/history",
    response_model=list[EventHistoryRead],
    tags=["event history"],
)
@operation_policy("resource_scoped", "audit.view", "record.history.view")
def get_digital_component_history(
    component_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    connection: Connection = Depends(get_connection, scope="function"),
):
    get_or_404(connection, "digital_components", component_id)
    return _entity_history(connection, "digital_component", component_id, limit, offset)
