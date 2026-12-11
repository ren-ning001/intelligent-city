from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool

from .shade_models import ShadePlanResult, ShadeRouteRequest
from .shade_service import get_shade_service


router = APIRouter(prefix="/api/routes/shade", tags=["shade"])


@router.post("/plan", response_model=ShadePlanResult)
async def plan_shade_route(request: ShadeRouteRequest) -> ShadePlanResult:
    try:
        return await run_in_threadpool(get_shade_service().plan, request)
    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
