from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

Code=Annotated[str,Field(min_length=3,max_length=32,pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")]
Position=Annotated[int,Field(ge=0,le=100)]
Density=Annotated[int,Field(ge=0,le=1000)]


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
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    code: Code
    frame_code: Code
    cluster_no: int=Field(ge=1,le=4)
    control_code: Code
    measured_density: Density
    remaining_flashes: int=Field(ge=0,le=30)

    # New light-box voucher evidence.  All fields are optional so the original
    # four-migration proof flow remains valid for older scan sheets.
    reel_code: Code | None = None
    reel_no: Code | None = None
    tray_code: Code | None = None
    frame_position: int | None = Field(default=None, ge=1, le=9999)
    border_density: Density | None = None
    edge_density: Density | None = None
    standard_code: Code | None = None
    standard_nominal: Density | None = None
    standard_value: Density | None = None
    nominal_density: Density | None = None
    head_reading: Density | None = None
    head_density: Density | None = None
    reel_head_reading: Density | None = None
    tail_reading: Density | None = None
    tail_density: Density | None = None
    reel_tail_reading: Density | None = None
    usage_note: str | None = Field(default=None, max_length=240)
    note: str | None = Field(default=None, max_length=240)
    annotation: str | None = Field(default=None, max_length=240)
    priority: str | None = Field(default=None, max_length=60)
    urgency: str | None = Field(default=None, max_length=60)
    shift_key: str | None = Field(default=None, max_length=80)
    calibration: dict[str, Any] | None = None


class ArchiveIn(BaseModel):
    proof_code: Code
    archive_label: Code


class RereadShiftIn(BaseModel):
    model_config = ConfigDict(extra="allow")

    shift_key: str = Field(min_length=1, max_length=80)
    capacity: int = Field(default=1, ge=0, le=100)
    note: str | None = Field(default=None, max_length=240)


class RereadRequestIn(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    request_key: str = Field(min_length=4, max_length=120)
    scan_id: int | None = Field(default=None, ge=1)
    proof_code: Code | None = None
    shift_key: str | None = Field(default=None, min_length=1, max_length=80)
    shift_date: str | None = Field(default=None, max_length=20)
    shift_label: str | None = Field(default=None, max_length=20)
    capacity: int | None = Field(default=None, ge=0, le=100)
    priority: str | None = Field(default=None, max_length=60)
    urgency: str | None = Field(default=None, max_length=60)
    usage_note: str | None = Field(default=None, max_length=240)
    note: str | None = Field(default=None, max_length=240)


class RereadResolveIn(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    actual_density: Density | None = None
    reading: Density | None = None
    density: Density | None = None
    measured_density: Density | None = None
    border_density: Density | None = None
    request_key: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=240)
