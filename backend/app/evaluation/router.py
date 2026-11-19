"""F3 Evaluate Route Performance. Coordinator runs it ("Xử lý"); Operations manager views it ("Xem")."""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import require
from app.auth.models import User
from app.auth.permissions import Function, Level
from app.db import get_db
from app.evaluation.models import Comparison
from app.evaluation.schemas import BaselineRouteOut, ComparisonOut, EvaluationOut, KpiOut
from app.evaluation.service import DISTANCE_TARGET_PCT, TIME_TARGET_PCT, ComparisonError, compare
from app.routing.metrics import travel_minutes
from app.routing.adjustment import original_routes
from app.routing.models import RoutePlan, RouteVersion
from app.routing.presenter import as_utc, plan_out
from app.routing.router import latest
from app.routing.schemas import StopOut

router = APIRouter(prefix="/api/evaluation", tags=["evaluation"])

can_view = require(Function.F3, Level.VIEW, Level.PROCESS)
can_process = require(Function.F3, Level.PROCESS)


class CompareIn(BaseModel):
    plan_id: str


def _comparison_out(db: Session, comparison: Comparison, plan: RoutePlan) -> ComparisonOut:
    snapshot = {s.store_code: s for r in original_routes(plan) for s in r.stops}
    capacities = {v.vehicle_code: v.capacity_kg for v in plan.vehicles}
    creator = db.get(User, comparison.created_by)
    routes = [
        BaselineRouteOut(
            route_id=f"{comparison.comparison_id}-B{route.route_number:02d}",
            vehicle_code=route.vehicle_code,
            capacity_kg=capacities[route.vehicle_code],
            load_kg=route.load_kg,
            distance_km=route.distance_km,
            travel_min=travel_minutes(route.distance_km),
            duration_min=route.duration_min,
            stops=[
                StopOut(
                    sequence=stop.sequence,
                    code=stop.store_code,
                    latitude=snapshot[stop.store_code].latitude,
                    longitude=snapshot[stop.store_code].longitude,
                    demand_kg=snapshot[stop.store_code].demand_kg,
                )
                for stop in route.stops
            ],
        )
        for route in comparison.routes
    ]
    used = {r.vehicle_code for r in routes}
    return ComparisonOut(
        comparison_id=comparison.comparison_id,
        plan_id=comparison.plan_id,
        created_at=as_utc(comparison.created_at),
        created_by=creator.display_name if creator else comparison.created_by,
        distance=KpiOut(
            baseline=comparison.baseline_total_km, optimised=comparison.optimised_total_km,
            reduction_pct=comparison.distance_reduction_pct, target_pct=DISTANCE_TARGET_PCT,
            met=comparison.distance_reduction_pct >= DISTANCE_TARGET_PCT,
        ),
        time=KpiOut(
            baseline=comparison.baseline_longest_min, optimised=comparison.optimised_longest_min,
            reduction_pct=comparison.time_reduction_pct, target_pct=TIME_TARGET_PCT,
            met=comparison.time_reduction_pct >= TIME_TARGET_PCT,
        ),
        kpi_met=comparison.kpi_met,
        baseline_routes=routes,
        baseline_unused_vehicles=[code for code in capacities if code not in used],
    )


def _plan_or_404(db: Session, plan_id: str) -> RoutePlan:
    plan = db.get(RoutePlan, plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy phương án tuyến.")
    return plan


@router.get("/latest", response_model=EvaluationOut, dependencies=[Depends(can_view)])
def latest_evaluation(db: Session = Depends(get_db)) -> EvaluationOut:
    plan = latest(db)
    if plan is None:
        return EvaluationOut(plan=None, comparison=None)
    comparison = db.scalar(select(Comparison).where(Comparison.plan_id == plan.plan_id))
    # FR04 decision Q4: the KPI view shows the original proposal, never the adjusted version.
    return EvaluationOut(plan=plan_out(db, plan, RouteVersion.ORIGINAL), comparison=_comparison_out(db, comparison, plan) if comparison else None)


@router.post("/comparisons", response_model=ComparisonOut)
def create_comparison(
    body: CompareIn, response: Response, db: Session = Depends(get_db), user: User = Depends(can_process)
) -> ComparisonOut:
    plan = _plan_or_404(db, body.plan_id)
    try:
        comparison, created = compare(db, plan, user.user_id)
    except ComparisonError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _comparison_out(db, comparison, plan)


def _number(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}"


@router.get("/comparisons/{comparison_id}/export", dependencies=[Depends(can_view)])
def export_comparison(comparison_id: str, db: Session = Depends(get_db)) -> Response:
    """TC15: the comparison table can be exported for the pilot report."""
    comparison = db.get(Comparison, comparison_id)
    if comparison is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy lần so sánh.")
    plan = db.get(RoutePlan, comparison.plan_id)
    view = _comparison_out(db, comparison, plan)
    optimised = plan_out(db, plan, RouteVersion.ORIGINAL)  # FR04 decision Q4
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Bảng so sánh hiệu quả tuyến FreshTrack (BRULE04)"])
    writer.writerow(["Mã lần so sánh", view.comparison_id, "Phương án tối ưu", view.plan_id])
    writer.writerow([])
    writer.writerow(["Chỉ số", "Baseline", "Tối ưu CVRP", "Tỷ lệ giảm (%)", "Mục tiêu (%)", "Kết quả"])
    for label, kpi in (("Tổng quãng đường (km)", view.distance), ("Thời gian hoàn thành phân phối (phút)", view.time)):
        writer.writerow([label, _number(kpi.baseline), _number(kpi.optimised), _number(kpi.reduction_pct), _number(kpi.target_pct, 0), "Đạt" if kpi.met else "Không đạt"])
    writer.writerow(["Kết luận đạt KPI", "", "", "", "", "Đạt" if view.kpi_met else "Không đạt"])
    for title, routes in (("Phương án baseline (BRULE03)", view.baseline_routes), ("Phương án tối ưu CVRP", optimised.routes)):
        writer.writerow([])
        writer.writerow([title])
        writer.writerow(["Xe", "Thứ tự điểm giao", "Tải (kg)", "Quãng đường (km)", "Thời gian (phút)"])
        for route in routes:
            order = " > ".join([optimised.warehouse.code, *[s.code for s in route.stops], optimised.warehouse.code])
            writer.writerow([route.vehicle_code, order, _number(route.load_kg), _number(route.distance_km), _number(route.duration_min, 1)])
    return Response(
        content="﻿" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="so_sanh_{comparison_id}.csv"'},
    )
