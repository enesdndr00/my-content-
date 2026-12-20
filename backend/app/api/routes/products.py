from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.competitor import CompetitorProduct
from app.models.product import Product
from app.models.user import User
from app.schemas.product import (
    ProductCreate,
    ProductFinanceSnapshot,
    ProductImportResponse,
    ProductResponse,
    ProductUpdate,
)
from app.services.product_import import ImportRejected
from app.services.product_import import import_products_csv as import_products_service
from app.services.finance_engine import (
    calculate_breakeven_price,
    calculate_unit_economics,
    expected_return_cost,
)

router = APIRouter()

_NOT_FOUND = "Ürün bulunamadı."
_DUPLICATE_SKU = "Bu pazaryerinde aynı stok koduna sahip bir ürününüz zaten kayıtlı."
_EMPTY_UPDATE = "Güncellenecek en az bir alan göndermelisiniz."
_NULLABLE_FIELDS = frozenset(
    {
        "sku",
        "category",
        "campaign_discount_percent",
        "ad_cost_per_unit",
        "return_rate_percent",
        "return_cost_per_return",
    }
)
_FIELD_LABELS = {
    "name": "Ürün adı",
    "marketplace": "Pazaryeri",
    "campaign_discount_percent": "Kampanya indirimi",
    "ad_cost_per_unit": "Reklam gideri",
    "return_rate_percent": "İade oranı",
    "return_cost_per_return": "İade başına gider",
    "purchase_cost": "Alış maliyeti",
    "current_price": "Satış fiyatı",
    "vat_rate": "KDV oranı",
    "commission_rate": "Komisyon oranı",
    "shipping_cost": "Kargo maliyeti",
    "packaging_cost": "Paketleme maliyeti",
}


def _owned_product(db: Session, user_id: int, product_id: int) -> Product:
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.user_id == user_id)
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    return product


def _commit_product(db: Session, product: Product) -> Product:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_DUPLICATE_SKU)
    db.refresh(product)
    return product


def product_cost_options(product: Product) -> dict[str, Decimal]:
    """Ürünün kampanya, reklam ve beklenen iade giderleri; boş alanlar sıfır sayılır."""
    return {
        "campaign_discount_percent": product.campaign_discount_percent or Decimal("0"),
        "ad_cost": product.ad_cost_per_unit or Decimal("0"),
        "return_cost": expected_return_cost(
            product.return_rate_percent or Decimal("0"),
            product.return_cost_per_return or Decimal("0"),
        ),
    }


def _finance_snapshot(product: Product) -> ProductFinanceSnapshot | None:
    if product.current_price is None or product.current_price <= 0:
        return None
    shipping = product.shipping_cost or Decimal("0")
    packaging = product.packaging_cost or Decimal("0")
    options = product_cost_options(product)
    try:
        eco = calculate_unit_economics(
            product.current_price,
            product.purchase_cost,
            product.vat_rate,
            product.commission_rate,
            shipping,
            packaging,
            **options,
        )
        plan = calculate_breakeven_price(
            product.purchase_cost,
            product.vat_rate,
            product.commission_rate,
            shipping,
            packaging,
            **options,
        )
    except ValueError:
        return None
    return ProductFinanceSnapshot(
        net_profit=eco.net_profit,
        net_margin_percent=eco.net_margin_percent,
        profit_status=eco.profit_status,
        profit_status_label=eco.profit_status_label,
        breakeven_price=plan.floor.sale_price,
    )


def _competitor_counts(db: Session, user_id: int, product_ids: list[int]) -> dict[int, int]:
    if not product_ids:
        return {}
    rows = db.execute(
        select(CompetitorProduct.product_id, func.count(CompetitorProduct.id))
        .where(
            CompetitorProduct.user_id == user_id,
            CompetitorProduct.product_id.in_(product_ids),
        )
        .group_by(CompetitorProduct.product_id)
    ).all()
    return {product_id: count for product_id, count in rows}


def _to_response(product: Product, competitor_count: int) -> ProductResponse:
    base = ProductResponse.model_validate(product)
    return base.model_copy(
        update={"finance": _finance_snapshot(product), "competitor_count": competitor_count}
    )


def _single_response(db: Session, user_id: int, product: Product) -> ProductResponse:
    counts = _competitor_counts(db, user_id, [product.id])
    return _to_response(product, counts.get(product.id, 0))


@router.post("", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
def create_product(
    body: ProductCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductResponse:
    product = Product(user_id=current_user.id, **body.model_dump())
    db.add(product)
    return _to_response(_commit_product(db, product), 0)


@router.post("/import", response_model=ProductImportResponse)
async def import_products_csv(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductImportResponse:
    """CSV dosyasını gövde olarak alır; geçerli satırları kaydeder, hatalıları raporlar."""
    raw = await request.body()
    try:
        return import_products_service(db, current_user.id, raw)
    except ImportRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("", response_model=list[ProductResponse])
def list_products(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ProductResponse]:
    products = list(
        db.scalars(
            select(Product)
            .where(Product.user_id == current_user.id)
            .order_by(Product.id.desc())
        ).all()
    )
    counts = _competitor_counts(db, current_user.id, [product.id for product in products])
    return [_to_response(product, counts.get(product.id, 0)) for product in products]


@router.get("/{product_id}", response_model=ProductResponse)
def get_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductResponse:
    product = _owned_product(db, current_user.id, product_id)
    return _single_response(db, current_user.id, product)


@router.put("/{product_id}", response_model=ProductResponse)
def update_product(
    product_id: int,
    body: ProductUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProductResponse:
    product = _owned_product(db, current_user.id, product_id)
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=_EMPTY_UPDATE,
        )
    for key, value in changes.items():
        if value is None and key not in _NULLABLE_FIELDS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{_FIELD_LABELS.get(key, key)} boş bırakılamaz.",
            )
    for key, value in changes.items():
        setattr(product, key, value)
    return _single_response(db, current_user.id, _commit_product(db, product))


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    product = _owned_product(db, current_user.id, product_id)
    db.delete(product)
    db.commit()
