from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, and_
from typing import Optional, List
from datetime import datetime

from . import models, schemas
from .enums import (
    ProjectStatus,
    IntentStatus,
    MilestoneStatus,
    MilestoneType,
    FollowUpStatus,
    FollowUpPriority,
    ProcessingCategory,
)

STATUS_ORDER = [
    ProjectStatus.ATTRACTING_INVESTMENT,
    ProjectStatus.NEGOTIATING,
    ProjectStatus.ESTABLISHED,
    ProjectStatus.UNDER_CONSTRUCTION,
    ProjectStatus.COMMISSIONED,
]

FORWARD_TRANSITIONS = {
    (ProjectStatus.ATTRACTING_INVESTMENT, ProjectStatus.NEGOTIATING),
    (ProjectStatus.NEGOTIATING, ProjectStatus.ESTABLISHED),
    (ProjectStatus.ESTABLISHED, ProjectStatus.UNDER_CONSTRUCTION),
    (ProjectStatus.UNDER_CONSTRUCTION, ProjectStatus.COMMISSIONED),
}

ROLLBACK_TRANSITIONS = {
    (ProjectStatus.NEGOTIATING, ProjectStatus.ATTRACTING_INVESTMENT),
    (ProjectStatus.ESTABLISHED, ProjectStatus.NEGOTIATING),
    (ProjectStatus.UNDER_CONSTRUCTION, ProjectStatus.ESTABLISHED),
    (ProjectStatus.COMMISSIONED, ProjectStatus.UNDER_CONSTRUCTION),
}


def validate_status_transition(
    from_status: ProjectStatus,
    to_status: ProjectStatus,
    reason: Optional[str] = None,
):
    if from_status == to_status:
        raise ValueError(f"项目已是「{to_status.value}」状态，无需变更")

    if (from_status, to_status) in FORWARD_TRANSITIONS:
        return

    if (from_status, to_status) in ROLLBACK_TRANSITIONS:
        if not reason or not reason.strip():
            raise ValueError(
                f"不允许从「{from_status.value}」退回到「{to_status.value}」，必须填写退回原因"
            )
        return

    from_idx = STATUS_ORDER.index(from_status)
    to_idx = STATUS_ORDER.index(to_status)
    if to_idx > from_idx:
        skipped = [s.value for s in STATUS_ORDER[from_idx + 1 : to_idx]]
        raise ValueError(
            f"不允许从「{from_status.value}」跳到「{to_status.value}」，"
            f"需依次经过：{' → '.join(skipped)}"
        )
    raise ValueError(
        f"不允许从「{from_status.value}」变更为「{to_status.value}」"
    )


def get_entity(db: Session, entity_id: int):
    return (
        db.query(models.Entity)
        .options(joinedload(models.Entity.capabilities))
        .filter(models.Entity.id == entity_id)
        .first()
    )


def get_entity_by_name(db: Session, name: str):
    return db.query(models.Entity).filter(models.Entity.name == name).first()


def list_entities(
    db: Session,
    region: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
):
    query = db.query(models.Entity)
    if region:
        query = query.filter(models.Entity.region == region)
    return query.offset(skip).limit(limit).all()


def create_entity(db: Session, obj_in: schemas.EntityCreate):
    capabilities_data = obj_in.capabilities.model_dump() if hasattr(obj_in, 'capabilities') else []
    entity_data = obj_in.model_dump(exclude={"capabilities"})
    db_entity = models.Entity(**entity_data)
    db.add(db_entity)
    db.flush()
    for cap_data in capabilities_data:
        db_cap = models.EntityCapability(entity_id=db_entity.id, **cap_data)
        db.add(db_cap)
    db.commit()
    db.refresh(db_entity)
    return get_entity(db, db_entity.id)


def update_entity(db: Session, entity_id: int, obj_in: schemas.EntityUpdate):
    db_entity = get_entity(db, entity_id)
    if not db_entity:
        return None
    update_data = obj_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_entity, field, value)
    db.commit()
    db.refresh(db_entity)
    return db_entity


def delete_entity(db: Session, entity_id: int):
    db_entity = get_entity(db, entity_id)
    if db_entity:
        db.delete(db_entity)
        db.commit()
    return db_entity


def add_entity_capability(
    db: Session, entity_id: int, cap_in: schemas.EntityCapabilityCreate
):
    db_cap = models.EntityCapability(entity_id=entity_id, **cap_in.model_dump())
    db.add(db_cap)
    db.commit()
    db.refresh(db_cap)
    return db_cap


def delete_entity_capability(db: Session, capability_id: int):
    db_cap = (
        db.query(models.EntityCapability)
        .filter(models.EntityCapability.id == capability_id)
        .first()
    )
    if db_cap:
        db.delete(db_cap)
        db.commit()
    return db_cap


def get_park(db: Session, park_id: int):
    return (
        db.query(models.IndustrialPark)
        .filter(models.IndustrialPark.id == park_id)
        .first()
    )


def list_parks(
    db: Session,
    park_type: Optional[str] = None,
    city: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
):
    query = db.query(models.IndustrialPark)
    if park_type:
        query = query.filter(models.IndustrialPark.park_type == park_type)
    if city:
        query = query.filter(models.IndustrialPark.city == city)
    return query.offset(skip).limit(limit).all()


def create_park(db: Session, obj_in: schemas.IndustrialParkCreate):
    db_park = models.IndustrialPark(**obj_in.model_dump())
    db.add(db_park)
    db.commit()
    db.refresh(db_park)
    return db_park


def update_park(db: Session, park_id: int, obj_in: schemas.IndustrialParkUpdate):
    db_park = get_park(db, park_id)
    if not db_park:
        return None
    update_data = obj_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_park, field, value)
    db.commit()
    db.refresh(db_park)
    return db_park


def delete_park(db: Session, park_id: int):
    db_park = get_park(db, park_id)
    if db_park:
        db.delete(db_park)
        db.commit()
    return db_park


def get_project(db: Session, project_id: int):
    return (
        db.query(models.Project)
        .options(
            joinedload(models.Project.categories),
            joinedload(models.Project.park),
            joinedload(models.Project.initiator),
            joinedload(models.Project.capacity_reports),
            joinedload(models.Project.capacity_follow_ups),
        )
        .filter(models.Project.id == project_id)
        .first()
    )


def list_projects(
    db: Session,
    status: Optional[ProjectStatus] = None,
    park_id: Optional[int] = None,
    initiator_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 100,
):
    query = db.query(models.Project)
    if status:
        query = query.filter(models.Project.status == status)
    if park_id:
        query = query.filter(models.Project.park_id == park_id)
    if initiator_id:
        query = query.filter(models.Project.initiator_id == initiator_id)
    return query.order_by(models.Project.created_at.desc()).offset(skip).limit(limit).all()


def create_project(db: Session, obj_in: schemas.ProjectCreate):
    categories_data = [c.model_dump() for c in obj_in.categories]
    project_data = obj_in.model_dump(exclude={"categories"})
    db_project = models.Project(**project_data)
    db.add(db_project)
    db.flush()
    for cat_data in categories_data:
        db_cat = models.ProjectCategory(project_id=db_project.id, **cat_data)
        db.add(db_cat)
    db.commit()
    db.refresh(db_project)
    return get_project(db, db_project.id)


def update_project(db: Session, project_id: int, obj_in: schemas.ProjectUpdate):
    db_project = get_project(db, project_id)
    if not db_project:
        return None
    update_data = obj_in.model_dump(exclude_unset=True)
    update_data.pop("status", None)
    for field, value in update_data.items():
        setattr(db_project, field, value)
    db.commit()
    db.refresh(db_project)
    return db_project


def delete_project(db: Session, project_id: int):
    db_project = get_project(db, project_id)
    if db_project:
        db.delete(db_project)
        db.commit()
    return db_project


def change_project_status(
    db: Session,
    project_id: int,
    to_status: ProjectStatus,
    operator: Optional[str] = None,
    reason: Optional[str] = None,
    remarks: Optional[str] = None,
):
    db_project = get_project(db, project_id)
    if not db_project:
        return None
    from_status = db_project.status
    validate_status_transition(from_status, to_status, reason=reason)
    db_project.status = to_status
    log = models.ProjectStatusLog(
        project_id=project_id,
        from_status=from_status,
        to_status=to_status,
        operator=operator,
        reason=reason,
        remarks=remarks,
    )
    db.add(log)
    db.commit()
    db.refresh(db_project)
    return db_project


def get_project_status_logs(db: Session, project_id: int):
    return (
        db.query(models.ProjectStatusLog)
        .filter(models.ProjectStatusLog.project_id == project_id)
        .order_by(models.ProjectStatusLog.changed_at.desc())
        .all()
    )


def get_intent(db: Session, intent_id: int):
    return (
        db.query(models.CooperationIntent)
        .options(
            joinedload(models.CooperationIntent.project),
            joinedload(models.CooperationIntent.submitter),
            joinedload(models.CooperationIntent.counterparty),
            joinedload(models.CooperationIntent.negotiations),
        )
        .filter(models.CooperationIntent.id == intent_id)
        .first()
    )


def list_intents(
    db: Session,
    project_id: Optional[int] = None,
    submitter_id: Optional[int] = None,
    status: Optional[IntentStatus] = None,
    skip: int = 0,
    limit: int = 100,
):
    query = db.query(models.CooperationIntent)
    if project_id:
        query = query.filter(models.CooperationIntent.project_id == project_id)
    if submitter_id:
        query = query.filter(models.CooperationIntent.submitter_id == submitter_id)
    if status:
        query = query.filter(models.CooperationIntent.status == status)
    return query.order_by(models.CooperationIntent.submitted_at.desc()).offset(skip).limit(limit).all()


def create_intent(db: Session, obj_in: schemas.CooperationIntentCreate):
    db_intent = models.CooperationIntent(**obj_in.model_dump())
    db.add(db_intent)
    project = (
        db.query(models.Project)
        .filter(models.Project.id == obj_in.project_id)
        .first()
    )
    if project and project.status == ProjectStatus.ATTRACTING_INVESTMENT:
        project.status = ProjectStatus.NEGOTIATING
        db.add(
            models.ProjectStatusLog(
                project_id=project.id,
                from_status=ProjectStatus.ATTRACTING_INVESTMENT,
                to_status=ProjectStatus.NEGOTIATING,
                reason="收到合作意向，转入洽谈阶段",
            )
        )
    db.commit()
    db.refresh(db_intent)
    return get_intent(db, db_intent.id)


def update_intent(db: Session, intent_id: int, obj_in: schemas.CooperationIntentUpdate):
    db_intent = get_intent(db, intent_id)
    if not db_intent:
        return None
    update_data = obj_in.model_dump(exclude_unset=True)
    if "status" in update_data and update_data["status"] != db_intent.status:
        if (
            update_data["status"] in [IntentStatus.REVIEWING, IntentStatus.IN_DISCUSSION]
            and db_intent.reviewed_at is None
        ):
            db_intent.reviewed_at = datetime.utcnow()
    for field, value in update_data.items():
        setattr(db_intent, field, value)
    db.commit()
    db.refresh(db_intent)
    return db_intent


def create_negotiation(
    db: Session, intent_id: int, obj_in: schemas.NegotiationRecordCreate
):
    db_neg = models.NegotiationRecord(intent_id=intent_id, **obj_in.model_dump())
    db.add(db_neg)
    intent = db.query(models.CooperationIntent).filter(models.CooperationIntent.id == intent_id).first()
    if intent and intent.status in [IntentStatus.SUBMITTED, IntentStatus.REVIEWING]:
        intent.status = IntentStatus.IN_DISCUSSION
        if intent.reviewed_at is None:
            intent.reviewed_at = datetime.utcnow()
    db.commit()
    db.refresh(db_neg)
    return db_neg


def list_negotiations(db: Session, intent_id: int):
    return (
        db.query(models.NegotiationRecord)
        .filter(models.NegotiationRecord.intent_id == intent_id)
        .order_by(models.NegotiationRecord.round, models.NegotiationRecord.held_at)
        .all()
    )


def approve_project(
    db: Session,
    project_id: int,
    approval_in: schemas.ProjectApprovalRequest,
):
    project = get_project(db, project_id)
    if not project:
        return None
    if project.approval:
        return None
    if project.status != ProjectStatus.NEGOTIATING:
        return None

    milestones_data = [m.model_dump() for m in approval_in.milestones]
    approval_data = approval_in.model_dump(
        exclude={"operator", "milestones"}
    )
    db_approval = models.ProjectApproval(project_id=project_id, **approval_data)
    db.add(db_approval)
    db.flush()

    for m_data in milestones_data:
        db_milestone = models.ProjectMilestone(project_id=project_id, **m_data)
        db.add(db_milestone)

    if not milestones_data:
        base_date = approval_in.approval_date
        from datetime import timedelta
        default_milestones = [
            (MilestoneType.FOUNDATION, "项目奠基开工", base_date + timedelta(days=30)),
            (MilestoneType.MAIN_STRUCTURE, "主体结构封顶", base_date + timedelta(days=210)),
            (MilestoneType.EQUIPMENT_INSTALLATION, "设备安装调试", base_date + timedelta(days=300)),
            (MilestoneType.TRIAL_PRODUCTION, "试生产", base_date + timedelta(days=360)),
            (MilestoneType.OFFICIAL_PRODUCTION, "正式投产运营", base_date + timedelta(days=390)),
        ]
        for i, (mtype, mname, mdate) in enumerate(default_milestones, 1):
            db_m = models.ProjectMilestone(
                project_id=project_id,
                sequence=i,
                milestone_type=mtype,
                name=mname,
                planned_date=mdate,
            )
            db.add(db_m)

    old_status = project.status
    project.status = ProjectStatus.ESTABLISHED
    db.add(
        models.ProjectStatusLog(
            project_id=project_id,
            from_status=old_status,
            to_status=ProjectStatus.ESTABLISHED,
            operator=approval_in.operator,
            reason=f"正式立项，文号：{approval_in.approval_number}",
        )
    )
    db.commit()
    db.refresh(project)
    return project


def get_project_approval(db: Session, project_id: int):
    return (
        db.query(models.ProjectApproval)
        .filter(models.ProjectApproval.project_id == project_id)
        .first()
    )


def get_milestone(db: Session, milestone_id: int):
    return (
        db.query(models.ProjectMilestone)
        .filter(models.ProjectMilestone.id == milestone_id)
        .first()
    )


def list_milestones(db: Session, project_id: int):
    return (
        db.query(models.ProjectMilestone)
        .filter(models.ProjectMilestone.project_id == project_id)
        .order_by(models.ProjectMilestone.sequence)
        .all()
    )


def create_milestone(db: Session, obj_in: schemas.ProjectMilestoneCreate):
    db_m = models.ProjectMilestone(**obj_in.model_dump())
    db.add(db_m)
    db.commit()
    db.refresh(db_m)
    return db_m


def update_milestone(
    db: Session, milestone_id: int, obj_in: schemas.ProjectMilestoneUpdate
):
    db_m = get_milestone(db, milestone_id)
    if not db_m:
        return None

    new_status = obj_in.status
    if new_status == MilestoneStatus.COMPLETED and db_m.status != MilestoneStatus.IN_PROGRESS:
        raise ValueError("里程碑必须先标记为「进行中」，才能完成")

    if new_status == MilestoneStatus.IN_PROGRESS and db_m.status not in (
        MilestoneStatus.NOT_STARTED,
        MilestoneStatus.DELAYED,
    ):
        if db_m.status != MilestoneStatus.IN_PROGRESS:
            raise ValueError(f"里程碑当前为「{db_m.status.value}」，不可标记为「进行中」")

    if new_status == MilestoneStatus.NOT_STARTED:
        raise ValueError("不允许将里程碑退回到「未启动」状态")

    all_before = (
        db.query(models.ProjectMilestone)
        .filter(
            models.ProjectMilestone.project_id == db_m.project_id,
            models.ProjectMilestone.sequence < db_m.sequence,
        )
        .all()
    )
    if new_status in (MilestoneStatus.IN_PROGRESS, MilestoneStatus.COMPLETED):
        for prev in all_before:
            if prev.status != MilestoneStatus.COMPLETED:
                raise ValueError(
                    f"前置里程碑「{prev.name}」尚未完成，不可推进当前里程碑"
                )

    update_data = obj_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_m, field, value)
    db.commit()
    db.refresh(db_m)

    project_id = db_m.project_id
    all_milestones = list_milestones(db, project_id)
    project = get_project(db, project_id)
    if not project:
        return db_m

    if all_milestones:
        last_m = max(all_milestones, key=lambda m: m.sequence)
        if (
            last_m.milestone_type == MilestoneType.OFFICIAL_PRODUCTION
            and last_m.status == MilestoneStatus.COMPLETED
        ):
            if project.status == ProjectStatus.UNDER_CONSTRUCTION:
                old_status = project.status
                project.status = ProjectStatus.COMMISSIONED
                db.add(
                    models.ProjectStatusLog(
                        project_id=project_id,
                        from_status=old_status,
                        to_status=ProjectStatus.COMMISSIONED,
                        reason="正式投产里程碑完成，项目已投产",
                    )
                )
                db.commit()

        if any(m.status == MilestoneStatus.IN_PROGRESS for m in all_milestones):
            if project.status == ProjectStatus.ESTABLISHED:
                old_status = project.status
                project.status = ProjectStatus.UNDER_CONSTRUCTION
                db.add(
                    models.ProjectStatusLog(
                        project_id=project_id,
                        from_status=old_status,
                        to_status=ProjectStatus.UNDER_CONSTRUCTION,
                        reason="里程碑推进中，项目进入建设期",
                    )
                )
                db.commit()

    return db_m


def get_overall_statistics(db: Session):
    projects = db.query(models.Project).all()
    total = len(projects)
    stat = {
        "total_projects": total,
        "attracting_investment_count": 0,
        "negotiating_count": 0,
        "established_count": 0,
        "under_construction_count": 0,
        "commissioned_count": 0,
        "total_planned_investment_10k": 0.0,
        "total_agreed_investment_10k": 0.0,
        "total_expected_output_value_10k": 0.0,
        "total_expected_jobs": 0,
    }
    for p in projects:
        if p.status == ProjectStatus.ATTRACTING_INVESTMENT:
            stat["attracting_investment_count"] += 1
        elif p.status == ProjectStatus.NEGOTIATING:
            stat["negotiating_count"] += 1
        elif p.status == ProjectStatus.ESTABLISHED:
            stat["established_count"] += 1
        elif p.status == ProjectStatus.UNDER_CONSTRUCTION:
            stat["under_construction_count"] += 1
        elif p.status == ProjectStatus.COMMISSIONED:
            stat["commissioned_count"] += 1
        stat["total_planned_investment_10k"] += p.planned_investment_10k or 0.0
        if p.approval:
            stat["total_agreed_investment_10k"] += p.approval.agreed_investment_10k or 0.0
        stat["total_expected_output_value_10k"] += p.expected_output_value_10k or 0.0
        stat["total_expected_jobs"] += p.expected_jobs or 0

    established_plus = stat["established_count"] + stat["under_construction_count"] + stat["commissioned_count"]
    stat["commission_rate"] = round(
        (stat["commissioned_count"] / established_plus * 100.0) if established_plus > 0 else 0.0,
        2,
    )

    parks = db.query(models.IndustrialPark).all()
    parks_stats = []
    for park in parks:
        park_projects = [p for p in projects if p.park_id == park.id]
        p_total = len(park_projects)
        p_est = sum(1 for p in park_projects if p.status == ProjectStatus.ESTABLISHED)
        p_uc = sum(1 for p in park_projects if p.status == ProjectStatus.UNDER_CONSTRUCTION)
        p_com = sum(1 for p in park_projects if p.status == ProjectStatus.COMMISSIONED)
        p_att = sum(1 for p in park_projects if p.status == ProjectStatus.ATTRACTING_INVESTMENT)
        p_neg = sum(1 for p in park_projects if p.status == ProjectStatus.NEGOTIATING)
        agreed = sum((p.approval.agreed_investment_10k or 0.0) for p in park_projects if p.approval)
        planned = sum(p.planned_investment_10k or 0.0 for p in park_projects)
        est_plus = p_est + p_uc + p_com
        parks_stats.append(
            {
                "park_id": park.id,
                "park_name": park.name,
                "park_type": park.park_type,
                "total_projects": p_total,
                "established_projects": p_est,
                "under_construction_projects": p_uc,
                "commissioned_projects": p_com,
                "attracting_projects": p_att,
                "negotiating_projects": p_neg,
                "total_agreed_investment_10k": round(agreed, 2),
                "total_planned_investment_10k": round(planned, 2),
                "commission_rate": round((p_com / est_plus * 100.0) if est_plus > 0 else 0.0, 2),
            }
        )

    cat_map = {}
    for p in projects:
        for c in p.categories:
            key = c.category
            if key not in cat_map:
                cat_map[key] = {"category": key, "project_count": 0, "total_investment_10k": 0.0, "total_capacity_tonnes": 0.0}
            cat_map[key]["project_count"] += 1
            cat_map[key]["total_investment_10k"] += p.planned_investment_10k or 0.0
            cat_map[key]["total_capacity_tonnes"] += p.expected_annual_capacity_tonnes or 0.0
    categories_stats = [
        {
            "category": k,
            "project_count": v["project_count"],
            "total_investment_10k": round(v["total_investment_10k"], 2),
            "total_capacity_tonnes": round(v["total_capacity_tonnes"], 2),
        }
        for k, v in cat_map.items()
    ]

    return {**stat, "parks": parks_stats, "categories": categories_stats}


def get_capacity_report(db: Session, report_id: int):
    return (
        db.query(models.MonthlyCapacityReport)
        .filter(models.MonthlyCapacityReport.id == report_id)
        .first()
    )


def list_capacity_reports(
    db: Session,
    project_id: Optional[int] = None,
    year: Optional[int] = None,
    skip: int = 0,
    limit: int = 100,
):
    query = db.query(models.MonthlyCapacityReport)
    if project_id:
        query = query.filter(models.MonthlyCapacityReport.project_id == project_id)
    if year:
        query = query.filter(models.MonthlyCapacityReport.report_year == year)
    return (
        query.order_by(
            models.MonthlyCapacityReport.report_year.desc(),
            models.MonthlyCapacityReport.report_month.desc(),
        )
        .offset(skip)
        .limit(limit)
        .all()
    )


def _get_promised_monthly_capacity(project: models.Project) -> float:
    if project.promised_monthly_capacity_tonnes:
        return project.promised_monthly_capacity_tonnes
    if project.expected_annual_capacity_tonnes:
        return project.expected_annual_capacity_tonnes / 12.0
    return 0.0


def _determine_priority(gap_pct: float) -> FollowUpPriority:
    if gap_pct >= 50:
        return FollowUpPriority.URGENT
    elif gap_pct >= 30:
        return FollowUpPriority.HIGH
    elif gap_pct >= 15:
        return FollowUpPriority.MEDIUM
    else:
        return FollowUpPriority.LOW


def create_capacity_report(db: Session, obj_in: schemas.MonthlyCapacityReportCreate):
    project = get_project(db, project_id=obj_in.project_id)
    if not project:
        return None
    if project.status != ProjectStatus.COMMISSIONED:
        raise ValueError("仅已投产项目可登记月度产能")

    existing = (
        db.query(models.MonthlyCapacityReport)
        .filter(
            models.MonthlyCapacityReport.project_id == obj_in.project_id,
            models.MonthlyCapacityReport.report_year == obj_in.report_year,
            models.MonthlyCapacityReport.report_month == obj_in.report_month,
        )
        .first()
    )
    if existing:
        raise ValueError("该月份的产能报告已存在，请勿重复登记")

    report_data = obj_in.model_dump()
    promised = _get_promised_monthly_capacity(project)

    if report_data.get("capacity_utilization_rate") is None and promised > 0:
        report_data["capacity_utilization_rate"] = round(
            (report_data["actual_output_tonnes"] / promised) * 100, 2
        )

    db_report = models.MonthlyCapacityReport(**report_data)
    db.add(db_report)
    db.flush()

    if promised > 0 and report_data["actual_output_tonnes"] < promised:
        gap_pct = round(
            ((promised - report_data["actual_output_tonnes"]) / promised) * 100, 2
        )
        priority = _determine_priority(gap_pct)
        follow_up = models.CapacityFollowUp(
            project_id=obj_in.project_id,
            report_id=db_report.id,
            title=f"{obj_in.report_year}年{obj_in.report_month}月产能未达标",
            description=(
                f"承诺月产能 {promised:.2f} 吨，实际产量 {report_data['actual_output_tonnes']:.2f} 吨，"
                f"缺口 {gap_pct:.2f}%。请跟进原因并推动产能爬坡。"
            ),
            status=FollowUpStatus.PENDING,
            priority=priority,
            gap_percentage=gap_pct,
            responsible_person=project.project_leader,
        )
        db.add(follow_up)

    db.commit()
    db.refresh(db_report)
    return db_report


def update_capacity_report(
    db: Session, report_id: int, obj_in: schemas.MonthlyCapacityReportUpdate
):
    db_report = get_capacity_report(db, report_id)
    if not db_report:
        return None

    update_data = obj_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_report, field, value)

    project = get_project(db, project_id=db_report.project_id)
    if project and "actual_output_tonnes" in update_data:
        promised = _get_promised_monthly_capacity(project)
        if promised > 0 and db_report.capacity_utilization_rate is None:
            db_report.capacity_utilization_rate = round(
                (update_data["actual_output_tonnes"] / promised) * 100, 2
            )

    db.commit()
    db.refresh(db_report)
    return db_report


def delete_capacity_report(db: Session, report_id: int):
    db_report = get_capacity_report(db, report_id)
    if db_report:
        db.delete(db_report)
        db.commit()
    return db_report


def get_follow_up(db: Session, follow_up_id: int):
    return (
        db.query(models.CapacityFollowUp)
        .filter(models.CapacityFollowUp.id == follow_up_id)
        .first()
    )


def list_follow_ups(
    db: Session,
    project_id: Optional[int] = None,
    status: Optional[FollowUpStatus] = None,
    priority: Optional[FollowUpPriority] = None,
    skip: int = 0,
    limit: int = 100,
):
    query = db.query(models.CapacityFollowUp)
    if project_id:
        query = query.filter(models.CapacityFollowUp.project_id == project_id)
    if status:
        query = query.filter(models.CapacityFollowUp.status == status)
    if priority:
        query = query.filter(models.CapacityFollowUp.priority == priority)
    return (
        query.order_by(models.CapacityFollowUp.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def create_follow_up(db: Session, obj_in: schemas.CapacityFollowUpCreate):
    project = get_project(db, project_id=obj_in.project_id)
    if not project:
        return None
    db_obj = models.CapacityFollowUp(**obj_in.model_dump())
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def update_follow_up(
    db: Session, follow_up_id: int, obj_in: schemas.CapacityFollowUpUpdate
):
    db_obj = get_follow_up(db, follow_up_id)
    if not db_obj:
        return None
    update_data = obj_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_obj, field, value)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def delete_follow_up(db: Session, follow_up_id: int):
    db_obj = get_follow_up(db, follow_up_id)
    if db_obj:
        db.delete(db_obj)
        db.commit()
    return db_obj


def get_project_capacity_curve(db: Session, project_id: int):
    project = get_project(db, project_id=project_id)
    if not project:
        return None

    promised = _get_promised_monthly_capacity(project)
    reports = list_capacity_reports(db, project_id=project_id, limit=1000)

    curve = []
    for r in reports:
        utilization = r.capacity_utilization_rate
        if utilization is None and promised > 0:
            utilization = round((r.actual_output_tonnes / promised) * 100, 2)
        curve.append(
            {
                "period": f"{r.report_year}-{r.report_month:02d}",
                "year": r.report_year,
                "month": r.report_month,
                "promised_capacity_tonnes": round(promised, 2),
                "actual_output_tonnes": round(r.actual_output_tonnes, 2),
                "utilization_rate": round(utilization or 0.0, 2),
            }
        )

    return {
        "project_id": project.id,
        "project_name": project.name,
        "promised_monthly_capacity_tonnes": round(promised, 2) if promised > 0 else None,
        "curve": sorted(curve, key=lambda x: (x["year"], x["month"])),
    }


def get_capacity_overview_statistics(db: Session):
    from sqlalchemy.orm import joinedload

    commissioned_projects = (
        db.query(models.Project)
        .options(
            joinedload(models.Project.park),
            joinedload(models.Project.categories),
            joinedload(models.Project.capacity_reports),
        )
        .filter(models.Project.status == ProjectStatus.COMMISSIONED)
        .all()
    )

    total_promised = 0.0
    total_actual = 0.0
    total_procurement = 0.0
    reporting_count = 0

    park_map = {}
    category_map = {}

    for p in commissioned_projects:
        promised = _get_promised_monthly_capacity(p)
        reports = p.capacity_reports or []
        latest_report = max(reports, key=lambda r: (r.report_year, r.report_month)) if reports else None

        actual = latest_report.actual_output_tonnes if latest_report else 0.0
        procurement = latest_report.local_material_procurement_10k if latest_report else 0.0

        total_promised += promised
        total_actual += actual
        total_procurement += procurement or 0.0
        if latest_report:
            reporting_count += 1

        if p.park:
            pid = p.park.id
            if pid not in park_map:
                park_map[pid] = {
                    "park_id": pid,
                    "park_name": p.park.name,
                    "park_type": p.park.park_type,
                    "commissioned_projects": 0,
                    "reporting_projects": 0,
                    "total_promised_capacity_tonnes": 0.0,
                    "total_actual_output_tonnes": 0.0,
                    "_utilization_rates": [],
                    "total_local_procurement_10k": 0.0,
                }
            park_map[pid]["commissioned_projects"] += 1
            park_map[pid]["total_promised_capacity_tonnes"] += promised
            park_map[pid]["total_actual_output_tonnes"] += actual
            park_map[pid]["total_local_procurement_10k"] += procurement or 0.0
            if latest_report:
                park_map[pid]["reporting_projects"] += 1
                if promised > 0:
                    park_map[pid]["_utilization_rates"].append((actual / promised) * 100)

        for c in p.categories:
            cat = c.category
            if cat not in category_map:
                category_map[cat] = {
                    "category": cat,
                    "project_count": 0,
                    "total_promised_capacity_tonnes": 0.0,
                    "total_actual_output_tonnes": 0.0,
                    "_utilization_rates": [],
                    "total_local_procurement_10k": 0.0,
                }
            category_map[cat]["project_count"] += 1
            category_map[cat]["total_promised_capacity_tonnes"] += promised
            category_map[cat]["total_actual_output_tonnes"] += actual
            category_map[cat]["total_local_procurement_10k"] += procurement or 0.0
            if latest_report and promised > 0:
                category_map[cat]["_utilization_rates"].append((actual / promised) * 100)

    parks_stats = []
    for v in park_map.values():
        rates = v.pop("_utilization_rates")
        avg_rate = round(sum(rates) / len(rates), 2) if rates else 0.0
        parks_stats.append(
            {
                **v,
                "average_utilization_rate": avg_rate,
                "total_promised_capacity_tonnes": round(v["total_promised_capacity_tonnes"], 2),
                "total_actual_output_tonnes": round(v["total_actual_output_tonnes"], 2),
                "total_local_procurement_10k": round(v["total_local_procurement_10k"], 2),
            }
        )

    categories_stats = []
    for v in category_map.values():
        rates = v.pop("_utilization_rates")
        avg_rate = round(sum(rates) / len(rates), 2) if rates else 0.0
        categories_stats.append(
            {
                **v,
                "average_utilization_rate": avg_rate,
                "total_promised_capacity_tonnes": round(v["total_promised_capacity_tonnes"], 2),
                "total_actual_output_tonnes": round(v["total_actual_output_tonnes"], 2),
                "total_local_procurement_10k": round(v["total_local_procurement_10k"], 2),
            }
        )

    overall_rate = round((total_actual / total_promised) * 100, 2) if total_promised > 0 else 0.0

    return {
        "total_commissioned_projects": len(commissioned_projects),
        "total_reporting_projects": reporting_count,
        "total_promised_capacity_tonnes": round(total_promised, 2),
        "total_actual_output_tonnes": round(total_actual, 2),
        "overall_utilization_rate": overall_rate,
        "total_local_procurement_10k": round(total_procurement, 2),
        "parks": parks_stats,
        "categories": categories_stats,
    }
