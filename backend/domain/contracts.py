from typing import Annotated

from pydantic import BaseModel, Field

Code=Annotated[str,Field(min_length=3,max_length=32,pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")]
Position=Annotated[int,Field(ge=0,le=100)]


class PointIn(BaseModel):
    x: Position
    y: Position
    gap_ms: int=Field(ge=1,le=1000)
    dwell_ms: int=Field(ge=1,le=400)


class ScanIn(BaseModel):
    code: Code
    frame_code: Code
    points: list[PointIn]=Field(min_length=10,max_length=80)


class ProofIn(BaseModel):
    code: Code
    frame_code: Code
    cluster_no: int=Field(ge=1,le=4)
    control_code: Code
    measured_density: int=Field(ge=0,le=1000)
    remaining_flashes: int=Field(ge=0,le=30)


class ArchiveIn(BaseModel):
    proof_code: Code
    archive_label: Code
