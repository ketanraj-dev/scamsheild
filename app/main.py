"""FastAPI text endpoint. Run from the project root: uvicorn app.main:app --reload."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app.inputs import ANALYZE_OPENAPI, AnalysisInput, parse_analyze_request
from core.config import Settings
from core.detector import Detector
from core.errors import ConfigurationError, KnowledgeBaseError, ProviderError
from core.guard import InjectionGuard
from core.rag import build_store
from core.schemas import AnalysisResult
from llm.provider import create_provider

app = FastAPI(title="ScamShield", version="0.2.1", description="Text and screenshot scam awareness")


@lru_cache
def get_detector() -> Detector:
    """Load expensive dependencies on first analysis, keeping health/docs key-free."""
    settings = Settings()
    provider = create_provider(settings)
    return Detector(
        provider,
        build_store(settings),
        settings.rag_top_k,
        settings.llm_max_attempts,
        guard=InjectionGuard(create_provider(settings, "guard"), settings.llm_max_attempts),
        vision_provider=create_provider(settings, "vision"),
    )


@app.exception_handler(ConfigurationError)
@app.exception_handler(KnowledgeBaseError)
async def configuration_error(request: Request, exc: Exception) -> JSONResponse:
    """Explain expected setup errors without including secrets or pasted messages."""
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.exception_handler(ProviderError)
async def provider_error(request: Request, exc: ProviderError) -> JSONResponse:
    """Give a predictable response for model failures rather than a false safe verdict."""
    return JSONResponse(status_code=502, content={"detail": str(exc)})


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness only: this endpoint does not check keys, model access or KB readiness."""
    return {"status": "ok", "phase": "2"}


@app.post("/analyze", response_model=AnalysisResult, openapi_extra=ANALYZE_OPENAPI)
def analyze(
    request: Annotated[AnalysisInput, Depends(parse_analyze_request)],
    detector: Annotated[Detector, Depends(get_detector)],
) -> AnalysisResult:
    """Analyze JSON text or a multipart screenshot through the same detector."""
    if request.image is not None:
        try:
            return detector.analyze_image(request.image, request.options)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"detail": str(exc)})
    return detector.analyze(request.text)
