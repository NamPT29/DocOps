from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, Numeric, text, CheckConstraint, UniqueConstraint, String, Text, BigInteger
from sqlalchemy.orm import relationship

from server.database import Base


class CaseEntryQcResult(Base):
    __tablename__ = "case_entry_qc_results"
    __table_args__ = (
        UniqueConstraint('case_id', 'round', name='uq_case_entry_qc_round'),
        CheckConstraint('round > 0', name='chk_round_positive'),
        CheckConstraint('reports_total >= 0', name='chk_reports_total_non_neg'),
        CheckConstraint('reports_assessed >= 0', name='chk_reports_assessed_non_neg'),
        CheckConstraint('error_reports >= 0', name='chk_error_reports_non_neg'),
        CheckConstraint('total_fields >= 0', name='chk_total_fields_non_neg'),
        CheckConstraint('error_fields >= 0', name='chk_error_fields_non_neg'),
        CheckConstraint('rate_percent >= 0 AND rate_percent <= 100', name='chk_rate_percent_range'),
        CheckConstraint("resolution = 'approved'", name='ck_entry_qc_resolution'),
        {"info": {"revision": "0014_entry_qc_resolution"}},
    )

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    case_id = Column(Integer, ForeignKey("project_cases.id", ondelete="CASCADE"), nullable=False, index=True)
    round = Column(Integer, nullable=False, default=1)
    
    reports_total = Column(Integer, nullable=False, default=0)
    reports_assessed = Column(Integer, nullable=False, default=0)
    error_reports = Column(Integer, nullable=False, default=0)
    
    total_fields = Column(Integer, nullable=False, default=0)
    error_fields = Column(Integer, nullable=False, default=0)
    
    rate_percent = Column(Numeric(6, 2), nullable=False, default=Decimal('0.00'))
    threshold_percent = Column(Numeric(5, 2), nullable=False)
    passed = Column(Boolean, nullable=False)
    
    resolution = Column(String(20), nullable=True, info={"revision": "0014_entry_qc_resolution"})
    resolution_reason = Column(Text, nullable=True, info={"revision": "0014_entry_qc_resolution"})
    resolved_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, info={"revision": "0014_entry_qc_resolution"})
    resolved_at = Column(DateTime, nullable=True, info={"revision": "0014_entry_qc_resolution"})
    
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )
    
    case = relationship("ProjectCase")
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    resolved_by = relationship("User", foreign_keys=[resolved_by_user_id])


class DossierEntryQcResult(Base):
    """Kết quả Check nhập liệu của một bộ hồ sơ (XH1; tính và chốt ở XH5, trả về người nhập ở XH6).

    Lưu kèm ngưỡng đã dùng (``threshold_percent``). Bộ không đạt được trả về người nhập; người nhập xác nhận đã xem
    (``acknowledged_at``, ``acknowledged_by_user_id``). Không có duyệt ngoại lệ của Admin (bỏ theo D4).
    """

    __tablename__ = "dossier_entry_qc_results"
    __table_args__ = (
        UniqueConstraint("case_id", "folder_key", "round", name="uq_dossier_entry_qc_round"),
        CheckConstraint("round > 0", name="ck_dossier_entry_qc_round_positive"),
        CheckConstraint(
            "reports_total >= 0 AND reports_assessed >= 0 AND error_reports >= 0 "
            "AND total_fields >= 0 AND error_fields >= 0",
            name="ck_dossier_entry_qc_counts_non_neg",
        ),
        CheckConstraint("rate_percent >= 0 AND rate_percent <= 100", name="ck_dossier_entry_qc_rate_range"),
        CheckConstraint(
            "(acknowledged_at IS NULL) = (acknowledged_by_user_id IS NULL)",
            name="ck_dossier_entry_qc_acknowledged",
        ),
        {"info": {"revision": "0025_dossier_assignments"}},
    )

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    case_id = Column(Integer, ForeignKey("project_cases.id", ondelete="CASCADE"), nullable=False, index=True)
    folder_key = Column(String(1024), nullable=False)
    round = Column(Integer, nullable=False, default=1)

    reports_total = Column(Integer, nullable=False, default=0)
    reports_assessed = Column(Integer, nullable=False, default=0)
    error_reports = Column(Integer, nullable=False, default=0)
    total_fields = Column(Integer, nullable=False, default=0)
    error_fields = Column(Integer, nullable=False, default=0)

    rate_percent = Column(Numeric(6, 2), nullable=False, default=Decimal("0.00"))
    threshold_percent = Column(Numeric(5, 2), nullable=False)
    passed = Column(Boolean, nullable=False)

    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )
    acknowledged_at = Column(DateTime, nullable=True)
    acknowledged_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
