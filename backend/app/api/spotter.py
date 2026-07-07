"""Spotter API — POST /spotter and GET /spotter/history."""

from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.spotter_agent import run_spotter
from app.agents.output import SpotterOutput
from app.agents.video_pipeline import spotter_video_workflow
from app.db.dbos import get_db
from app.db.models import SpotterRun, User

router = APIRouter(prefix="/spotter", tags=["spotter"])

# Cap history to keep the response snappy — no pagination needed yet.
_HISTORY_LIMIT = 50


class SpotterRequest(BaseModel):
    content: str
    user_uuid: str | None = None


class RunSummary(BaseModel):
    id: str
    input_preview: str
    output: SpotterOutput
    created_at: str


def _run_id(content: str, user_uuid: str) -> str:
    """Cache key (not cryptographic) — dedup identical content from the same user."""
    return hashlib.md5(f"{content}\x00{user_uuid}".encode()).hexdigest()


@router.post("", response_model=SpotterOutput)
async def spotter_text(
    request: SpotterRequest,
    db: Session = Depends(get_db),
) -> SpotterOutput:
    """Spotter text content. If user_uuid provided, caches by md5(content+user_uuid)."""
    # Validate user_uuid exists before using it for caching/storage.
    # A stale or fabricated UUID would cause an FK violation on insert.
    user_uuid = request.user_uuid
    if user_uuid and not db.query(User).filter_by(uuid=user_uuid).first():
        raise HTTPException(status_code=404, detail="Unknown user_uuid")

    if user_uuid:
        run_id = _run_id(request.content, user_uuid)
        existing = db.query(SpotterRun).filter_by(id=run_id).first()
        if existing:
            cached = SpotterOutput.model_validate(existing.output)
            cached.run_id = run_id
            return cached

    try:
        result = await run_spotter(content=request.content)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if user_uuid:
        try:
            run = SpotterRun(
                id=run_id,
                user_uuid=user_uuid,
                input_text=request.content,
                output=result.model_dump(),
            )
            db.add(run)
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.query(SpotterRun).filter_by(id=run_id).first()
            if existing:
                cached = SpotterOutput.model_validate(existing.output)
                cached.run_id = run_id
                return cached

        result.run_id = run_id

    return result


@router.get("/history", response_model=list[RunSummary])
def get_history(user_uuid: str, db: Session = Depends(get_db)) -> list[RunSummary]:
    """Return spotter runs for a user, newest first."""
    runs = (
        db.query(SpotterRun)
        .filter_by(user_uuid=user_uuid)
        .order_by(SpotterRun.created_at.desc())
        .limit(_HISTORY_LIMIT)
        .all()
    )
    return [
        RunSummary(
            id=r.id,
            input_preview=r.input_text[:120],
            output=SpotterOutput.model_validate(r.output),
            created_at=r.created_at.isoformat(),
        )
        for r in runs
    ]


class VideoSpotterRequest(BaseModel):
    upload_id: str
    user_uuid: str | None = None


@router.post("/video", response_model=SpotterOutput)
async def spotter_video(
    request: VideoSpotterRequest,
    db: Session = Depends(get_db),
) -> SpotterOutput:
    """Spotter video content through the video analysis pipeline.

    Validates user_uuid, deduplicates by upload_id, and stores the run.
    """
    user_uuid = request.user_uuid
    if user_uuid and not db.query(User).filter_by(uuid=user_uuid).first():
        raise HTTPException(status_code=404, detail="Unknown user_uuid")

    if user_uuid:
        run_id = _run_id(request.upload_id, user_uuid)
        existing = db.query(SpotterRun).filter_by(id=run_id).first()
        if existing:
            cached = SpotterOutput.model_validate(existing.output)
            cached.run_id = run_id
            return cached

    try:
        result = await spotter_video_workflow(request.upload_id, request.user_uuid)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if user_uuid:
        try:
            run = SpotterRun(
                id=run_id,
                user_uuid=user_uuid,
                input_text=request.upload_id,
                output=result.model_dump(),
            )
            db.add(run)
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.query(SpotterRun).filter_by(id=run_id).first()
            if existing:
                cached = SpotterOutput.model_validate(existing.output)
                cached.run_id = run_id
                return cached

        result.run_id = run_id

    return result


__all__ = ["router"]
