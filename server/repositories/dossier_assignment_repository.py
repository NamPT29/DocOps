"""Phân công theo bộ hồ sơ (bảng dossier_assignments, XH1/XH2)."""

from server.models import CaseInputAssignment, DossierAssignment, ProjectDocumentAsset
from server.repositories.base import BaseRepository


class DossierAssignmentRepository(BaseRepository[DossierAssignment]):
    model = DossierAssignment

    def active_for_project(self, project_id: int) -> list[DossierAssignment]:
        return (
            self.session.query(DossierAssignment)
            .filter(
                DossierAssignment.project_id == project_id,
                DossierAssignment.ended_at.is_(None),
            )
            .all()
        )

    def active_for_case(self, case_id: int, role: str) -> list[DossierAssignment]:
        return (
            self.session.query(DossierAssignment)
            .filter(
                DossierAssignment.case_id == case_id,
                DossierAssignment.role == role,
                DossierAssignment.ended_at.is_(None),
            )
            .all()
        )

    def active_asset_paths(self, case_id: int) -> list[str]:
        return [
            row[0]
            for row in self.session.query(ProjectDocumentAsset.relative_path)
            .filter(
                ProjectDocumentAsset.case_id == case_id,
                ProjectDocumentAsset.status == "active",
            )
            .all()
        ]

    def active_case_input_assignment(self, case_id: int) -> CaseInputAssignment | None:
        return (
            self.session.query(CaseInputAssignment)
            .filter(
                CaseInputAssignment.case_id == case_id,
                CaseInputAssignment.ended_at.is_(None),
            )
            .first()
        )
