import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import allow_roles, current_user, password_user
from app.models import (
    AuditLog, EquipmentCategory, EquipmentType, EquipmentUnit, Fine, Laboratory,
    Loan, Manager, MaintenanceTechnician, LaboratoryTechnician, RepairTicket,
    Reservation, RestockRequest, Student, StudyProgram, User,
)
from app.schemas import (
    CategoryCreate, EquipmentTypeCreate, EquipmentUnitCreate, EquipmentUnitUpdate, FineCreate,
    LaboratoryCreate, Login, PasswordChange, RepairCreate, ReservationCreate,
    RestockCreate, ReturnInput, StudyProgramCreate, UserCreate, UserUpdate,
)
from app.security import create_token, hash_password, verify_password

router = APIRouter()


def log(db, user, action, entity, entity_id, details=None):
    db.add(AuditLog(actor_user_id=user.user_id, action=action, entity=entity,
                    entity_id=str(entity_id), details=details or {}))


def student_profile(db, user_id):
    return db.scalar(select(Student).where(Student.user_id == user_id))


def ensure_unique_name(db, model, name, id_field, current_id=None, detail="Name already exists"):
    existing = db.scalar(select(model).where(model.name == name))
    if existing and getattr(existing, id_field) != current_id:
        raise HTTPException(409, detail)


@router.post("/auth/login")
def login(data: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email))
    if not user or not user.is_active or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return {"access_token": create_token(user.user_id), "token_type": "bearer",
            "must_change_password": user.must_change_password, "role": user.role}


@router.get("/auth/me")
def me(user: User = Depends(password_user)):
    return {"user_id": user.user_id, "email": user.email, "role": user.role,
            "must_change_password": user.must_change_password}


@router.get("/profile")
def profile(db: Session = Depends(get_db), user: User = Depends(current_user)):
    result = {"user_id": user.user_id, "email": user.email, "role": user.role}
    tables = {
        "student": Student,
        "laboratory_technician": LaboratoryTechnician,
        "maintenance_technician": MaintenanceTechnician,
        "manager": Manager,
    }
    table = tables.get(user.role)
    if table:
        item = db.scalar(select(table).where(table.user_id == user.user_id))
        if item:
            result["details"] = {key: value for key, value in item.__dict__.items() if not key.startswith("_")}
    return result


@router.post("/auth/change-password")
def change_password(data: PasswordChange, db: Session = Depends(get_db),
                    user: User = Depends(password_user)):
    if not verify_password(data.old_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(data.new_password)
    user.must_change_password = False
    db.commit()
    return {"message": "Password changed"}


# Manager-only account and reference-data management
@router.post("/users")
def create_user(data: UserCreate, db: Session = Depends(get_db),
                actor: User = Depends(allow_roles("manager"))):
    if db.scalar(select(User).where(User.email == data.email)):
        raise HTTPException(409, "Email already exists")
    user = User(email=data.email, password_hash=hash_password(data.password),
                role=data.role, must_change_password=True)
    db.add(user)
    db.flush()
    if data.role == "student":
        if not data.study_program_id or not data.employee_or_matriculation_number:
            raise HTTPException(400, "Student requires study_program_id and matriculation number")
        profile = Student(user_id=user.user_id, matriculation_number=data.employee_or_matriculation_number,
                          first_name=data.first_name, last_name=data.last_name,
                          study_program_id=data.study_program_id)
    elif data.role == "laboratory_technician":
        if not data.laboratory_id or not data.employee_or_matriculation_number:
            raise HTTPException(400, "Laboratory technician requires laboratory_id and employee number")
        profile = LaboratoryTechnician(user_id=user.user_id, employee_number=data.employee_or_matriculation_number,
                                       first_name=data.first_name, last_name=data.last_name,
                                       laboratory_id=data.laboratory_id)
    elif data.role == "maintenance_technician":
        if not data.laboratory_id or not data.employee_or_matriculation_number:
            raise HTTPException(400, "Maintenance technician requires laboratory_id and employee number")
        profile = MaintenanceTechnician(user_id=user.user_id, employee_number=data.employee_or_matriculation_number,
                                        first_name=data.first_name, last_name=data.last_name,
                                        laboratory_id=data.laboratory_id)
    else:
        if not data.employee_or_matriculation_number:
            raise HTTPException(400, "Manager requires employee number")
        profile = Manager(user_id=user.user_id, employee_number=data.employee_or_matriculation_number,
                          first_name=data.first_name, last_name=data.last_name)
    db.add(profile)
    log(db, actor, "create", "user", user.user_id)
    db.commit()
    return {"user_id": user.user_id, "email": user.email, "role": user.role}


@router.get("/users")
def list_users(db: Session = Depends(get_db), _=Depends(allow_roles("manager"))):
    users = db.scalars(select(User)).all()
    return [{"user_id": user.user_id, "email": user.email, "role": user.role,
             "is_active": user.is_active, "must_change_password": user.must_change_password,
             "last_login_at": user.last_login_at} for user in users]


@router.patch("/users/{user_id}")
def update_user(user_id: int, data: UserUpdate, db: Session = Depends(get_db),
                actor: User = Depends(allow_roles("manager"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    changes = {key: value for key, value in data.model_dump(exclude_unset=True).items() if value is not None}
    if "email" in changes:
        other = db.scalar(select(User).where(User.email == changes["email"], User.user_id != user_id))
        if other:
            raise HTTPException(409, "Email already exists")
        user.email = changes["email"]
    table = {"student": Student, "laboratory_technician": LaboratoryTechnician,
             "maintenance_technician": MaintenanceTechnician, "manager": Manager}.get(user.role)
    profile = db.scalar(select(table).where(table.user_id == user_id)) if table else None
    if profile:
        for field in ("first_name", "last_name"):
            if field in changes:
                setattr(profile, field, changes[field])
        if user.role == "student" and "study_program_id" in changes:
            profile.study_program_id = changes["study_program_id"]
        if user.role in ("laboratory_technician", "maintenance_technician") and "laboratory_id" in changes:
            profile.laboratory_id = changes["laboratory_id"]
    log(db, actor, "update", "user", user_id, changes)
    db.commit()
    return {"message": "User updated"}


@router.patch("/users/{user_id}/deactivate")
def deactivate_user(user_id: int, db: Session = Depends(get_db),
                    actor: User = Depends(allow_roles("manager"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    if user.user_id == actor.user_id:
        raise HTTPException(400, "You cannot deactivate your own account")
    user.is_active = False
    log(db, actor, "deactivate", "user", user_id)
    db.commit()
    return {"message": "User deactivated"}


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, db: Session = Depends(get_db),
                   actor: User = Depends(allow_roles("manager"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    temporary_password = secrets.token_urlsafe(12)
    user.password_hash = hash_password(temporary_password)
    user.must_change_password = True
    log(db, actor, "reset_password", "user", user_id)
    db.commit()
    return {"temporary_password": temporary_password, "must_change_password": True}


@router.post("/categories")
def create_category(data: CategoryCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    ensure_unique_name(db, EquipmentCategory, data.name, "category_id", detail="Category already exists")
    item = EquipmentCategory(name=data.name)
    db.add(item); db.flush(); log(db, actor, "create", "category", item.category_id); db.commit()
    return item


@router.patch("/categories/{category_id}")
def update_category(category_id: int, data: CategoryCreate, db: Session = Depends(get_db),
                    actor: User = Depends(allow_roles("manager"))):
    item = db.get(EquipmentCategory, category_id)
    if not item: raise HTTPException(404, "Category not found")
    ensure_unique_name(db, EquipmentCategory, data.name, "category_id", category_id, "Category already exists")
    item.name = data.name
    log(db, actor, "update", "category", category_id); db.commit()
    return item


@router.get("/categories")
def categories(db: Session = Depends(get_db), _=Depends(current_user)):
    return db.scalars(select(EquipmentCategory)).all()


@router.post("/laboratories")
def create_laboratory(data: LaboratoryCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    ensure_unique_name(db, Laboratory, data.name, "laboratory_id", detail="Laboratory already exists")
    item = Laboratory(**data.model_dump()); db.add(item); db.flush()
    log(db, actor, "create", "laboratory", item.laboratory_id); db.commit(); return item


@router.patch("/laboratories/{laboratory_id}")
def update_laboratory(laboratory_id: int, data: LaboratoryCreate, db: Session = Depends(get_db),
                      actor: User = Depends(allow_roles("manager"))):
    item = db.get(Laboratory, laboratory_id)
    if not item: raise HTTPException(404, "Laboratory not found")
    ensure_unique_name(db, Laboratory, data.name, "laboratory_id", laboratory_id, "Laboratory already exists")
    item.name = data.name; item.location = data.location
    log(db, actor, "update", "laboratory", laboratory_id); db.commit()
    return item


@router.get("/laboratories")
def laboratories(db: Session = Depends(get_db), _=Depends(current_user)):
    return db.scalars(select(Laboratory)).all()


@router.post("/study-programs")
def create_study_program(data: StudyProgramCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    ensure_unique_name(db, StudyProgram, data.name, "study_program_id", detail="Study program already exists")
    item = StudyProgram(**data.model_dump()); db.add(item); db.flush()
    log(db, actor, "create", "study_program", item.study_program_id); db.commit(); return item


@router.patch("/study-programs/{program_id}")
def update_study_program(program_id: int, data: StudyProgramCreate, db: Session = Depends(get_db),
                         actor: User = Depends(allow_roles("manager"))):
    item = db.get(StudyProgram, program_id)
    if not item: raise HTTPException(404, "Study program not found")
    ensure_unique_name(db, StudyProgram, data.name, "study_program_id", program_id, "Study program already exists")
    item.name = data.name; item.degree_level = data.degree_level
    log(db, actor, "update", "study_program", program_id); db.commit()
    return item


@router.get("/study-programs")
def study_programs(db: Session = Depends(get_db), _=Depends(current_user)):
    return db.scalars(select(StudyProgram)).all()


@router.post("/equipment-types")
def create_equipment_type(data: EquipmentTypeCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    item = EquipmentType(**data.model_dump()); db.add(item); db.flush()
    log(db, actor, "create", "equipment_type", item.type_id); db.commit(); return item


@router.patch("/equipment-types/{type_id}")
def update_equipment_type(type_id: int, data: EquipmentTypeCreate, db: Session = Depends(get_db),
                          actor: User = Depends(allow_roles("manager"))):
    item = db.get(EquipmentType, type_id)
    if not item: raise HTTPException(404, "Equipment type not found")
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    log(db, actor, "update", "equipment_type", type_id); db.commit()
    return item


@router.patch("/equipment-types/{type_id}/deactivate")
def deactivate_equipment_type(type_id: int, db: Session = Depends(get_db),
                              actor: User = Depends(allow_roles("manager"))):
    item = db.get(EquipmentType, type_id)
    if not item: raise HTTPException(404, "Equipment type not found")
    item.is_active = False
    log(db, actor, "deactivate", "equipment_type", type_id); db.commit()
    return {"message": "Equipment type deactivated"}


@router.get("/equipment-types")
def equipment_types(db: Session = Depends(get_db), _=Depends(current_user)):
    return db.scalars(select(EquipmentType).where(EquipmentType.is_active.is_(True))).all()


@router.post("/equipment-units")
def create_equipment_unit(data: EquipmentUnitCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    item = EquipmentUnit(**data.model_dump()); db.add(item); db.flush()
    log(db, actor, "create", "equipment_unit", item.unit_id); db.commit(); return item


@router.get("/equipment-units")
def equipment_units(db: Session = Depends(get_db), _=Depends(current_user)):
    return db.scalars(select(EquipmentUnit).where(EquipmentUnit.deleted_at.is_(None))).all()


@router.patch("/equipment-units/{unit_id}")
def update_equipment_unit(unit_id: int, data: EquipmentUnitUpdate, db: Session = Depends(get_db),
                          actor: User = Depends(allow_roles("manager"))):
    item = db.get(EquipmentUnit, unit_id)
    if not item or item.deleted_at: raise HTTPException(404, "Equipment unit not found")
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(item, key, value)
    log(db, actor, "update", "equipment_unit", unit_id); db.commit()
    return item


@router.patch("/equipment-units/{unit_id}/retire")
def retire_unit(unit_id: int, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    unit = db.get(EquipmentUnit, unit_id)
    if not unit: raise HTTPException(404, "Equipment unit not found")
    if unit.status == "on_loan": raise HTTPException(400, "Return the equipment before retiring it")
    unit.deleted_at = datetime.now(timezone.utc); unit.status = "out_of_service"
    log(db, actor, "retire", "equipment_unit", unit_id); db.commit()
    return {"message": "Equipment unit retired"}


# Reservations: students request; technicians decide.
@router.post("/reservations")
def create_reservation(data: ReservationCreate, db: Session = Depends(get_db), actor: User = Depends(current_user)):
    if data.pickup_window_end <= data.pickup_window_start or data.planned_return_at <= data.pickup_window_end:
        raise HTTPException(400, "Reservation dates are not in the correct order")
    unit = db.get(EquipmentUnit, data.unit_id)
    if not unit or unit.deleted_at or unit.status != "available":
        raise HTTPException(409, "Equipment is not available")
    equipment_type = db.get(EquipmentType, unit.type_id)
    if not equipment_type or not equipment_type.is_active:
        raise HTTPException(409, "This equipment type is inactive")
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        if not profile: raise HTTPException(400, "Student profile is missing")
        student_id = profile.student_id
    elif actor.role in ("manager", "laboratory_technician"):
        if not data.student_id: raise HTTPException(400, "student_id is required")
        student_id = data.student_id
    else:
        raise HTTPException(403, "You cannot create reservations")
    if not db.get(Student, student_id): raise HTTPException(404, "Student not found")
    item = Reservation(unit_id=data.unit_id, student_id=student_id, created_by_user_id=actor.user_id,
                       pickup_window_start=data.pickup_window_start, pickup_window_end=data.pickup_window_end,
                       planned_return_at=data.planned_return_at, status="pending")
    db.add(item); db.flush(); log(db, actor, "request", "reservation", item.reservation_id)
    db.commit(); return item


@router.get("/reservations")
def list_reservations(db: Session = Depends(get_db), actor: User = Depends(current_user)):
    query = select(Reservation)
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        query = query.where(Reservation.student_id == (profile.student_id if profile else -1))
    elif actor.role not in ("manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot view reservations")
    return db.scalars(query.order_by(Reservation.reservation_id.desc())).all()


@router.patch("/reservations/{reservation_id}/decision")
def decide_reservation(reservation_id: int, decision: str, db: Session = Depends(get_db),
                       actor: User = Depends(allow_roles("laboratory_technician"))):
    item = db.get(Reservation, reservation_id)
    if not item or item.status != "pending": raise HTTPException(404, "Pending reservation not found")
    unit = db.get(EquipmentUnit, item.unit_id)
    if decision not in ("approved", "rejected"): raise HTTPException(400, "Decision must be approved or rejected")
    if decision == "approved":
        if unit.status != "available": raise HTTPException(409, "Equipment is no longer available")
        unit.status = "reserved"
    item.status = decision
    log(db, actor, decision, "reservation", reservation_id); db.commit()
    return item


@router.delete("/reservations/{reservation_id}")
def cancel_reservation(reservation_id: int, db: Session = Depends(get_db), actor: User = Depends(current_user)):
    item = db.get(Reservation, reservation_id)
    if not item: raise HTTPException(404, "Reservation not found")
    profile = student_profile(db, actor.user_id)
    if actor.role == "student" and (not profile or item.student_id != profile.student_id):
        raise HTTPException(403, "You can only cancel your own reservation")
    if actor.role not in ("student", "manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot cancel reservations")
    if actor.role == "student" and item.status != "pending":
        raise HTTPException(400, "Students can only cancel pending requests")
    if item.status not in ("pending", "approved"): raise HTTPException(400, "Reservation cannot be cancelled")
    item.status = "cancelled"; item.cancelled_at = datetime.now(timezone.utc)
    unit = db.get(EquipmentUnit, item.unit_id)
    if unit.status == "reserved": unit.status = "available"
    log(db, actor, "cancel", "reservation", reservation_id); db.commit()
    return {"message": "Reservation cancelled"}


# Loans, returns and manual fines.
@router.post("/loans/issue/{reservation_id}")
def issue_loan(reservation_id: int, db: Session = Depends(get_db),
               actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    reservation = db.get(Reservation, reservation_id)
    if not reservation or reservation.status != "approved": raise HTTPException(400, "Reservation is not approved")
    unit = db.get(EquipmentUnit, reservation.unit_id)
    loan = Loan(unit_id=unit.unit_id, student_id=reservation.student_id, reservation_id=reservation.reservation_id,
                issued_by_user_id=actor.user_id, due_at=reservation.planned_return_at)
    db.add(loan); reservation.status = "fulfilled"; unit.status = "on_loan"
    db.flush(); log(db, actor, "issue", "loan", loan.loan_id); db.commit(); return loan


@router.get("/loans")
def list_loans(db: Session = Depends(get_db), actor: User = Depends(current_user)):
    query = select(Loan)
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        query = query.where(Loan.student_id == (profile.student_id if profile else -1))
    elif actor.role not in ("manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot view loans")
    return db.scalars(query.order_by(Loan.loan_id.desc())).all()


@router.post("/loans/{loan_id}/return")
def return_loan(loan_id: int, data: ReturnInput, db: Session = Depends(get_db),
                actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    loan = db.get(Loan, loan_id)
    if not loan or loan.returned_at: raise HTTPException(404, "Open loan not found")
    loan.returned_at = datetime.now(timezone.utc); loan.received_by_user_id = actor.user_id
    loan.return_condition = data.return_condition; loan.notes = data.notes
    unit = db.get(EquipmentUnit, loan.unit_id)
    if data.return_condition == "damaged":
        unit.status = "in_repair"; unit.condition = "worn"
        ticket = RepairTicket(unit_id=unit.unit_id, loan_id=loan.loan_id,
                              damage_description=data.notes or "Damage reported during return",
                              reported_by_user_id=actor.user_id)
        db.add(ticket)
    else:
        unit.status = "available"
    log(db, actor, "return", "loan", loan_id); db.commit()
    return {"message": "Return recorded", "equipment_status": unit.status}


@router.post("/fines")
def create_fine(data: FineCreate, db: Session = Depends(get_db),
                actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    if not db.get(Loan, data.loan_id): raise HTTPException(404, "Loan not found")
    item = Fine(**data.model_dump()); db.add(item); db.flush()
    log(db, actor, "create", "fine", item.fine_id); db.commit(); return item


@router.get("/fines")
def list_fines(db: Session = Depends(get_db), actor: User = Depends(current_user)):
    query = select(Fine)
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        loans = select(Loan.loan_id).where(Loan.student_id == (profile.student_id if profile else -1))
        query = query.where(Fine.loan_id.in_(loans))
    elif actor.role not in ("manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot view fines")
    return db.scalars(query).all()


@router.patch("/fines/{fine_id}/paid")
def pay_fine(fine_id: int, db: Session = Depends(get_db),
             actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    item = db.get(Fine, fine_id)
    if not item: raise HTTPException(404, "Fine not found")
    item.paid_at = datetime.now(timezone.utc)
    log(db, actor, "mark_paid", "fine", fine_id); db.commit(); return item


@router.patch("/fines/{fine_id}/waive")
def waive_fine(fine_id: int, reason: str, db: Session = Depends(get_db),
               actor: User = Depends(allow_roles("manager"))):
    item = db.get(Fine, fine_id)
    if not item: raise HTTPException(404, "Fine not found")
    item.waived_at = datetime.now(timezone.utc); item.waived_by_user_id = actor.user_id; item.reason = reason
    log(db, actor, "waive", "fine", fine_id); db.commit(); return item


# Repairs and restocking.
@router.post("/repair-tickets")
def report_damage(data: RepairCreate, db: Session = Depends(get_db),
                  actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    unit = db.get(EquipmentUnit, data.unit_id)
    if not unit: raise HTTPException(404, "Equipment not found")
    unit.status = "in_repair"
    item = RepairTicket(**data.model_dump(), reported_by_user_id=actor.user_id)
    db.add(item); db.flush(); log(db, actor, "report_damage", "repair_ticket", item.repair_ticket_id)
    db.commit(); return item


@router.get("/repair-tickets")
def list_repairs(db: Session = Depends(get_db), actor: User = Depends(current_user)):
    if actor.role not in ("manager", "laboratory_technician", "maintenance_technician"):
        raise HTTPException(403, "You cannot view repair tickets")
    return db.scalars(select(RepairTicket).order_by(RepairTicket.repair_ticket_id.desc())).all()


@router.patch("/repair-tickets/{ticket_id}/repaired")
def mark_repaired(ticket_id: int, db: Session = Depends(get_db),
                  actor: User = Depends(allow_roles("maintenance_technician"))):
    item = db.get(RepairTicket, ticket_id)
    if not item or item.status != "pending": raise HTTPException(404, "Pending repair not found")
    item.status = "repaired"; item.repaired_by_user_id = actor.user_id; item.repaired_at = datetime.now(timezone.utc)
    log(db, actor, "mark_repaired", "repair_ticket", ticket_id); db.commit(); return item


@router.patch("/repair-tickets/{ticket_id}/approve")
def approve_repair(ticket_id: int, db: Session = Depends(get_db),
                   actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    item = db.get(RepairTicket, ticket_id)
    if not item or item.status != "repaired": raise HTTPException(400, "Repair has not been marked repaired")
    item.status = "approved"; item.repair_approved_by_user_id = actor.user_id
    item.repair_approved_at = datetime.now(timezone.utc); item.resolved_at = datetime.now(timezone.utc)
    db.get(EquipmentUnit, item.unit_id).status = "available"
    log(db, actor, "approve_repair", "repair_ticket", ticket_id); db.commit(); return item


@router.patch("/repair-tickets/{ticket_id}/propose-unrepairable")
def propose_unrepairable(ticket_id: int, db: Session = Depends(get_db),
                         actor: User = Depends(allow_roles("maintenance_technician"))):
    item = db.get(RepairTicket, ticket_id)
    if not item or item.status not in ("pending", "repaired"): raise HTTPException(400, "Ticket cannot be changed")
    item.status = "unrepairable_proposed"; item.unrepairable_proposed_by_user_id = actor.user_id
    item.unrepairable_proposed_at = datetime.now(timezone.utc)
    log(db, actor, "propose_unrepairable", "repair_ticket", ticket_id); db.commit(); return item


@router.patch("/repair-tickets/{ticket_id}/confirm-unrepairable")
def confirm_unrepairable(ticket_id: int, db: Session = Depends(get_db),
                         actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    item = db.get(RepairTicket, ticket_id)
    if not item or item.status != "unrepairable_proposed": raise HTTPException(400, "No unrepairable proposal exists")
    item.status = "unrepairable"; item.unrepairable_confirmed_by_user_id = actor.user_id
    item.unrepairable_confirmed_at = datetime.now(timezone.utc); item.resolved_at = datetime.now(timezone.utc)
    unit = db.get(EquipmentUnit, item.unit_id); unit.status = "out_of_service"
    unit.deleted_at = datetime.now(timezone.utc)
    log(db, actor, "confirm_unrepairable", "repair_ticket", ticket_id); db.commit(); return item


@router.post("/restock-requests")
def request_restock(data: RestockCreate, db: Session = Depends(get_db),
                    actor: User = Depends(allow_roles("laboratory_technician"))):
    if not db.get(EquipmentType, data.type_id): raise HTTPException(404, "Equipment type not found")
    item = RestockRequest(**data.model_dump(), requested_by_user_id=actor.user_id)
    db.add(item); db.flush(); log(db, actor, "create", "restock_request", item.restock_request_id)
    db.commit(); db.refresh(item); return item


@router.get("/restock-requests")
def list_restock(db: Session = Depends(get_db),
                 actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    return db.scalars(select(RestockRequest)).all()


@router.patch("/restock-requests/{request_id}/decision")
def decide_restock(request_id: int, decision: str, db: Session = Depends(get_db),
                   actor: User = Depends(allow_roles("manager"))):
    item = db.get(RestockRequest, request_id)
    if not item or item.status != "proposed": raise HTTPException(404, "Proposed request not found")
    if decision not in ("approved", "rejected"): raise HTTPException(400, "Decision must be approved or rejected")
    item.status = decision; item.decided_by_user_id = actor.user_id; item.decided_at = datetime.now(timezone.utc)
    log(db, actor, decision, "restock_request", request_id); db.commit(); return item


@router.get("/audit-logs")
def audit_logs(db: Session = Depends(get_db), _=Depends(allow_roles("manager"))):
    return db.scalars(select(AuditLog).order_by(AuditLog.audit_log_id.desc())).all()
