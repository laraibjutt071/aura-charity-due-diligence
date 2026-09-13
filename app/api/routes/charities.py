"""Phase 2 charity identification endpoint."""
from fastapi import APIRouter

from app.agents.graph import get_graph
from app.core.errors import IntakeValidationError
from app.core.logging import get_logger
from app.schemas.charity import IdentifyRequest, IdentifyResponse

router = APIRouter(prefix="/api/v1/charities", tags=["charities"])
logger = get_logger("api.charities")


@router.post("/identify", response_model=IdentifyResponse)
async def identify_charity(request: IdentifyRequest) -> IdentifyResponse:
    cleaned = request.query.strip()
    if not cleaned:
        raise IntakeValidationError("Please enter a charity name or EIN.")

    graph = get_graph()
    result_state = graph.invoke({"user_query": cleaned})

    status = result_state.get("status", "")

    if status in ("intake_error", "lookup_error"):
        errors = result_state.get("errors", [])
        message = errors[-1] if errors else "AURA could not process that request."
        raise IntakeValidationError(message)

    identity_status = result_state.get("identity_status")
    if identity_status is None:
        # Defensive: graph ended without reaching identity resolution.
        raise IntakeValidationError("AURA could not process that request.")

    organization = result_state.get("selected_organization")
    candidates = result_state.get("candidates", [])

    logger.info("Charity identification result: status=%s", identity_status)

    return IdentifyResponse(
        status=identity_status,
        organization=organization,
        confidence=result_state.get("identity_confidence"),
        reasons=result_state.get("identity_reasons", []),
        candidates=candidates,
    )
