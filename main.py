from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database import Base, engine, get_db
from models import Category, Expense
from routers.planned import report_router as planned_report_router
from routers.planned import router as planned_router
from schemas import (
    CategoryCreate,
    CategoryRead,
    ExpenseCreate,
    ExpenseRead,
    SummaryResponse,
    SummaryRow,
)

UPLOAD_DIR = Path(__file__).resolve().parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Pistachio Farm Accounting", version="0.2.0")

# همان مسیرها با و بدون پیشوند api (سازگاری با پروکسی و اتصال مستقیم)
app.include_router(planned_router)
app.include_router(planned_router, prefix="/api")
app.include_router(planned_report_router)
app.include_router(planned_report_router, prefix="/api")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)


@app.get("/health")
def health():
    return {
        "ok": True,
        "version": "0.2.0",
        "features": {"planned_expenses": True},
    }


@app.get("/api/health")
def health_api():
    return health()


@app.get("/categories", response_model=list[CategoryRead])
def list_categories(db: Session = Depends(get_db)):
    return db.scalars(select(Category).order_by(Category.name)).all()


@app.post("/categories", response_model=CategoryRead)
def create_category(payload: CategoryCreate, db: Session = Depends(get_db)):
    exists = db.scalar(select(Category).where(Category.name == payload.name.strip()))
    if exists:
        raise HTTPException(status_code=400, detail="دسته با این نام وجود دارد")
    cat = Category(name=payload.name.strip())
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return cat


@app.get("/expenses", response_model=list[ExpenseRead])
def list_expenses(
    category_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
):
    q = select(Expense).order_by(Expense.expense_date.desc(), Expense.id.desc())
    if category_id is not None:
        q = q.where(Expense.category_id == category_id)
    if date_from is not None:
        q = q.where(Expense.expense_date >= date_from)
    if date_to is not None:
        q = q.where(Expense.expense_date <= date_to)
    return db.scalars(q).all()


@app.post("/expenses", response_model=ExpenseRead)
def create_expense(payload: ExpenseCreate, db: Session = Depends(get_db)):
    cat = db.get(Category, payload.category_id)
    if not cat:
        raise HTTPException(status_code=400, detail="دسته نامعتبر است")
    row = Expense(
        category_id=payload.category_id,
        title=payload.title.strip(),
        amount=payload.amount,
        expense_date=payload.expense_date,
        notes=(payload.notes.strip() if payload.notes else None),
        receipt_path=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@app.post("/expenses/with-receipt", response_model=ExpenseRead)
async def create_expense_with_receipt(
    category_id: int = Form(...),
    title: str = Form(...),
    amount: str = Form(...),
    expense_date: date = Form(...),
    notes: str | None = Form(None),
    receipt: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    cat = db.get(Category, category_id)
    if not cat:
        raise HTTPException(status_code=400, detail="دسته نامعتبر است")
    try:
        amt = Decimal(amount)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="مبلغ نامعتبر است") from exc
    if amt <= 0:
        raise HTTPException(status_code=400, detail="مبلغ باید مثبت باشد")

    receipt_rel: str | None = None
    if receipt and receipt.filename:
        safe_name = Path(receipt.filename).name
        dest_name = f"{date.today().isoformat()}_{safe_name}"
        dest = UPLOAD_DIR / dest_name
        content = await receipt.read()
        if len(content) > 8 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="فایل بیش از حد بزرگ است (حداکثر ۸ مگابایت)")
        dest.write_bytes(content)
        receipt_rel = dest_name

    row = Expense(
        category_id=category_id,
        title=title.strip(),
        amount=amt,
        expense_date=expense_date,
        notes=(notes.strip() if notes else None),
        receipt_path=receipt_rel,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@app.delete("/expenses/{expense_id}")
def delete_expense(expense_id: int, db: Session = Depends(get_db)):
    row = db.get(Expense, expense_id)
    if not row:
        raise HTTPException(status_code=404, detail="یافت نشد")
    if row.receipt_path:
        p = UPLOAD_DIR / row.receipt_path
        if p.exists():
            p.unlink()
    db.delete(row)
    db.commit()
    return {"deleted": True}


@app.get("/receipts/{filename}")
def get_receipt(filename: str, db: Session = Depends(get_db)):
    """مطمئن شوید فقط فایل‌های ثبت‌شده قابل دسترسی‌اند."""
    row = db.scalar(select(Expense).where(Expense.receipt_path == filename))
    if not row:
        raise HTTPException(status_code=404)
    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path)


@app.get("/report/summary", response_model=SummaryResponse)
def report_summary(
    date_from: date | None = None,
    date_to: date | None = None,
    category_id: int | None = None,
    db: Session = Depends(get_db),
):
    q = (
        select(
            Category.id.label("category_id"),
            Category.name.label("category_name"),
            func.coalesce(func.sum(Expense.amount), 0).label("total"),
            func.count(Expense.id).label("count"),
        )
        .join(Category, Category.id == Expense.category_id)
    )
    if date_from is not None:
        q = q.where(Expense.expense_date >= date_from)
    if date_to is not None:
        q = q.where(Expense.expense_date <= date_to)
    if category_id is not None:
        q = q.where(Expense.category_id == category_id)
    q = q.group_by(Category.id, Category.name).order_by(Category.name)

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
    return SummaryResponse(
        from_date=date_from,
        to_date=date_to,
        category_id=category_id,
        rows=rows,
        grand_total=grand,
    )

