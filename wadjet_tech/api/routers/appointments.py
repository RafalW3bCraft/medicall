"""
Appointments router.

POST /appointments      — create an appointment and run coordination workflow
GET  /appointments/{id} — get workflow status and result
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from wadjet_tech.api import store as app_store
from wadjet_tech.calle.real_adapter import RealCallEAdapter
from wadjet_tech.core.models import Appointment, AppointmentSlot
from wadjet_tech.engine.coordinator import CoordinationEngine
from wadjet_tech.engine.handoff import HandoffGenerator

router = APIRouter()


class AppointmentRequest(BaseModel):
    patient_name: str
    patient_phone: str
    clinic_name: str
    appointment_date: str
    appointment_time: str
    language: str = "English"
    region: str | None = None
    alternative_slots: list[AppointmentSlot] = []
    max_retry_attempts: int = 3


class WorkflowStatusResponse(BaseModel):
    appointment_id: str
    appointment_date: str
    appointment_time: str
    workflow_id: str
    state: str
    attempt_number: int
    disposition: str | None
    workflow_action: str | None
    handoff_id: str | None
    error: str | None


@router.post("/", response_model=WorkflowStatusResponse, status_code=201)
async def create_appointment(body: AppointmentRequest) -> WorkflowStatusResponse:
    """Create an appointment and immediately run the coordination workflow."""
    appointment = Appointment(**body.model_dump())
    app_store.appointments[appointment.id] = appointment

    engine = CoordinationEngine(
        phone_port=RealCallEAdapter(),
        event_store=app_store.event_store,
        # Wire HandoffGenerator to the shared handoffs store
        handoff_generator=HandoffGenerator(store=app_store.handoffs),
    )

    record = await engine.run(appointment)
    app_store.workflows[record.id] = record

    return _to_response(appointment.id, record)


@router.get("/{appointment_id}", response_model=WorkflowStatusResponse)
async def get_appointment_status(appointment_id: str) -> WorkflowStatusResponse:
    """Get the latest workflow status for an appointment."""
    record = next(
        (r for r in app_store.workflows.values() if r.appointment_id == appointment_id),
        None,
    )
    if not record:
        raise HTTPException(status_code=404, detail="Appointment not found")
    return _to_response(appointment_id, record)


def _to_response(appointment_id: str, record) -> WorkflowStatusResponse:
    decision = record.policy_decision
    appointment = app_store.appointments[appointment_id]
    return WorkflowStatusResponse(
        appointment_id=appointment_id,
        appointment_date=appointment.appointment_date,
        appointment_time=appointment.appointment_time,
        workflow_id=record.id,
        state=record.state.value,
        attempt_number=record.attempt_number,
        disposition=decision.disposition if decision else None,
        workflow_action=decision.workflow_action if decision else None,
        handoff_id=record.handoff_id,
        error=record.error,
    )
