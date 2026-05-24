from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database import get_db
from models import Category, PlannedExpense
from schemas import (
    PlannedExpenseCreate,
    PlannedExpenseRead,
    PlannedSummaryResponse,
    SummaryRow,
)

router = APIRouter(tags=["planned-expenses"])
report_router = APIRouter(prefix="/report", tags=["planned-report"])


@router.get("/planned-expenses", response_model=list[PlannedExpenseRead])
def list_planned_expenses(
    due_from: date | None = None,
    due_to: date | None = None,
    db: Session = Depends(get_db),
):
    q = select(PlannedExpense).order_by(PlannedExpense.due_date.asc(), PlannedExpense.id.asc())
    if due_from is not None:
        q = q.where(PlannedExpense.due_date >= due_from)
    if due_to is not None:
        q = q.where(PlannedExpense.due_date <= due_to)
    return db.scalars(q).all()


@router.post("/planned-expenses", response_model=PlannedExpenseRead)
def create_planned_expense(payload: PlannedExpenseCreate, db: Session = Depends(get_db)):
    cat = db.get(Category, payload.category_id)
    if not cat:
        raise HTTPException(status_code=400, detail="دسته نامعتبر است")
    row = PlannedExpense(
        category_id=payload.category_id,
        title=payload.title.strip(),
        amount=payload.amount,
        due_date=payload.due_date,
        notes=(payload.notes.strip() if payload.notes else None),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/planned-expenses/{planned_id}")
def delete_planned_expense(planned_id: int, db: Session = Depends(get_db)):
    row = db.get(PlannedExpense, planned_id)
    if not row:
        raise HTTPException(status_code=404, detail="یافت نشد")
    db.delete(row)
    db.commit()
    return {"deleted": True}


@report_router.get("/planned-summary", response_model=PlannedSummaryResponse)
def report_planned_summary(db: Session = Depends(get_db)):
    q = (
        select(
            Category.id.label("category_id"),
            Category.name.label("category_name"),
            func.coalesce(func.sum(PlannedExpense.amount), 0).label("total"),
            func.count(PlannedExpense.id).label("count"),
        )
        .select_from(PlannedExpense)
        .join(Category, PlannedExpense.category_id == Category.id)
        .group_by(Category.id, Category.name)
        .order_by(Category.name)
    )
    rows_raw = db.execute(q).all()
    rows = [
        SummaryRow(
            category_id=r.category_id,
            category_name=r.category_name,
            total=Decimal(str(r.total)),
            count=int(r.count),
        )
        for r in rows_raw
    ]
    grand = sum((r.total for r in rows), Decimal("0"))
    return PlannedSummaryResponse(rows=rows, grand_total=grand)
