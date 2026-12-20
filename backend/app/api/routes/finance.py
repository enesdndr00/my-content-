from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.finance import FinanceSimulateRequest, FinanceSimulateResponse
from app.services.finance_engine import (
    CRITICAL_MARGIN_LIMIT,
    calculate_breakeven_price,
    calculate_target_price,
    calculate_unit_economics,
    expected_return_cost,
)

router = APIRouter()


@router.post("/simulate", response_model=FinanceSimulateResponse)
def simulate_finance(
    body: FinanceSimulateRequest,
    _current_user: User = Depends(get_current_user),
) -> FinanceSimulateResponse:
    """Anlık fiyat senaryosu. Kayıt açmaz, analiz hakkını düşürmez."""
    try:
        options = {
            "campaign_discount_percent": body.campaign_discount_percent,
            "ad_cost": body.ad_cost_per_unit,
            "return_cost": expected_return_cost(body.return_rate_percent, body.return_cost_per_return),
        }
        eco = calculate_unit_economics(
            body.sale_price,
            body.purchase_cost,
            body.vat_rate,
            body.commission_rate,
            body.shipping_cost,
            body.packaging_cost,
            **options,
        )
        plan = calculate_breakeven_price(
            body.purchase_cost,
            body.vat_rate,
            body.commission_rate,
            body.shipping_cost,
            body.packaging_cost,
            **options,
        )
        critical = calculate_target_price(
            body.purchase_cost,
            body.vat_rate,
            body.commission_rate,
            body.shipping_cost,
            body.packaging_cost,
            target_margin=CRITICAL_MARGIN_LIMIT,
            **options,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return FinanceSimulateResponse(
        sale_price=eco.sale_price,
        purchase_cost=eco.purchase_cost,
        commission_amount=eco.commission_amount,
        commission_vat=eco.commission_vat,
        commission_total=eco.commission_total,
        sales_vat=eco.sales_vat,
        purchase_vat=eco.purchase_vat,
        shipping_vat=eco.shipping_vat,
        packaging_vat=eco.packaging_vat,
        input_vat=eco.input_vat,
        net_vat=eco.net_vat,
        shipping_cost=eco.shipping_cost,
        packaging_cost=eco.packaging_cost,
        paid_price=eco.paid_price,
        campaign_discount_percent=eco.campaign_discount_percent,
        ad_cost=eco.ad_cost,
        return_cost=eco.return_cost,
        net_profit=eco.net_profit,
        net_margin_percent=eco.net_margin_percent,
        profit_status=eco.profit_status,
        profit_status_label=eco.profit_status_label,
        breakeven_price=plan.floor.sale_price,
        breakeven_note=plan.floor.note,
        critical_margin_price=critical.sale_price,
        critical_margin_note=critical.note,
        recommended_price_15=plan.margin_15.sale_price,
        recommended_price_15_note=plan.margin_15.note,
        recommended_price_25=plan.margin_25.sale_price,
        recommended_price_25_note=plan.margin_25.note,
    )
