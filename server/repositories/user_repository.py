from sqlalchemy import case, func, literal, or_
from sqlalchemy.orm import aliased

from server.models import (
    AssignedDocument,
    AssignedDocumentReviewAssignment,
    DossierAssignment,
    DossierEntryQcResult,
    Project,
    ProjectAssignmentHistory,
    ProjectCase,
    ProjectMember,
    ProjectPdfDeletionAudit,
    ProjectUploadSession,
    RemovedWorkCredit,
    Submission,
    SubmissionQualityAssessment,
    SubmissionReviewAssignment,
    SubmissionReviewHistory,
    SubmissionReviewSeen,
    SubmissionViewPresence,
    User,
    UserLockEvent,
    UserLoginSession,
)
from server.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    model = User

    def get_by_username(self, username: str) -> User | None:
        return self.session.query(User).filter(User.username == username).first()

    def list_all(self) -> list[User]:
        return self.session.query(User).all()

    def input_user_ids(self) -> set[int]:
        return {
            user_id
            for user_id, in self.session.query(User.id).filter(
                User.role != "admin"
            ).all()
        }

    def user_map(self, user_ids: list[int] | set[int]) -> dict[int, User]:
        if not user_ids:
            return {}
        return {
            user.id: user
            for user in self.session.query(User).filter(User.id.in_(user_ids)).all()
        }

    def active_admins_for_update(self) -> list[User]:
        """Unlocked admins, row-locked so two admins cannot lock each other at once."""
        return self.session.query(User).filter(
            User.role == "admin",
            User.is_locked.is_(False),
        ).with_for_update().all()

    def add_lock_event(self, event: UserLockEvent) -> UserLockEvent:
        self.session.add(event)
        return event

    def lock_events(self, user_id: int) -> list[tuple[UserLockEvent, str | None]]:
        """Lock log of one account, newest first, with the actor's username."""
        actor = aliased(User)
        return self.session.query(UserLockEvent, actor.username).outerjoin(
            actor, actor.id == UserLockEvent.actor_user_id
        ).filter(
            UserLockEvent.user_id == user_id
        ).order_by(UserLockEvent.created_at.desc(), UserLockEvent.id.desc()).all()

    def reviewer_project_names(self, user_id: int) -> list[str]:
        """Projects where the user is an active reviewer (a CTV may not review)."""
        rows = self.session.query(Project.name).join(
            ProjectMember, ProjectMember.project_id == Project.id
        ).filter(
            ProjectMember.user_id == user_id,
            ProjectMember.member_role == "reviewer",
            ProjectMember.is_active.is_(True),
        ).order_by(Project.name).all()
        return [name for name, in rows]

    def _active_member_role(self, user_id: int, member_role: str):
        return self.session.query(ProjectMember.user_id).filter(
            ProjectMember.user_id == user_id,
            ProjectMember.member_role == member_role,
            ProjectMember.is_active.is_(True),
        ).first()

    def capability_flags(self, user_id: int) -> tuple[bool, bool]:
        """Có được vào trang nhập / kiểm tra không.

        XH9d: từ XH3/XH4 không còn giao sẵn văn bản, nhân viên tự xin bộ hồ sơ ngay trên các tab này, nên thành viên
        đang hoạt động của nhóm nhập / nhóm kiểm tra ở một dự án cũng được (trước đây chỉ người đã được giao / đã nhập).
        """
        can_input = bool(
            self._active_member_role(user_id, "input")
            or self.session.query(AssignedDocument.id).filter(
                AssignedDocument.assigned_to_user_id == user_id
            ).first()
            or self.session.query(Submission.id).filter(
                Submission.created_by_user_id == user_id
            ).first()
        )
        can_review = bool(
            self._active_member_role(user_id, "reviewer")
            or self.session.query(AssignedDocumentReviewAssignment.document_id).filter(
                AssignedDocumentReviewAssignment.reviewer_user_id == user_id
            ).first()
            or self.session.query(SubmissionReviewAssignment.submission_id).filter(
                SubmissionReviewAssignment.reviewer_user_id == user_id
            ).first()
        )
        return can_input, can_review

    def capability_flags_map(
        self,
        user_ids: list[int] | set[int],
    ) -> dict[int, tuple[bool, bool]]:
        """Return input/review capability flags in one bounded query."""
        normalized_ids = {int(user_id) for user_id in user_ids}
        if not normalized_ids:
            return {}

        flags = {user_id: (False, False) for user_id in normalized_ids}
        capability_rows = self.session.query(
            AssignedDocument.assigned_to_user_id.label("user_id"),
            literal(1).label("can_input"),
            literal(0).label("can_review"),
        ).filter(
            AssignedDocument.assigned_to_user_id.in_(normalized_ids)
        ).union_all(
            self.session.query(
                Submission.created_by_user_id.label("user_id"),
                literal(1).label("can_input"),
                literal(0).label("can_review"),
            ).filter(Submission.created_by_user_id.in_(normalized_ids)),
            self.session.query(
                AssignedDocumentReviewAssignment.reviewer_user_id.label("user_id"),
                literal(0).label("can_input"),
                literal(1).label("can_review"),
            ).filter(
                AssignedDocumentReviewAssignment.reviewer_user_id.in_(normalized_ids)
            ),
            self.session.query(
                SubmissionReviewAssignment.reviewer_user_id.label("user_id"),
                literal(0).label("can_input"),
                literal(1).label("can_review"),
            ).filter(
                SubmissionReviewAssignment.reviewer_user_id.in_(normalized_ids)
            ),
            # XH9d: thành viên đang hoạt động của nhóm nhập / kiểm tra (như capability_flags).
            self.session.query(
                ProjectMember.user_id.label("user_id"),
                case((ProjectMember.member_role == "input", 1), else_=0).label("can_input"),
                case((ProjectMember.member_role == "reviewer", 1), else_=0).label("can_review"),
            ).filter(
                ProjectMember.user_id.in_(normalized_ids),
                ProjectMember.is_active.is_(True),
            ),
        ).subquery()
        rows = self.session.query(
            capability_rows.c.user_id,
            func.max(capability_rows.c.can_input),
            func.max(capability_rows.c.can_review),
        ).group_by(capability_rows.c.user_id).all()
        for user_id, input_flag, review_flag in rows:
            flags[user_id] = (bool(input_flag), bool(review_flag))
        return flags

    def deletion_blockers(self, user_id: int) -> list[str]:
        """Return historical records whose attribution must not be erased."""
        checks = (
            (
                "kết quả đánh giá chất lượng",
                SubmissionQualityAssessment.submission_id,
                or_(
                    SubmissionQualityAssessment.input_user_id == user_id,
                    SubmissionQualityAssessment.reviewer_user_id == user_id,
                ),
            ),
            (
                "lịch sử kiểm duyệt",
                SubmissionReviewHistory.id,
                or_(
                    SubmissionReviewHistory.input_user_id == user_id,
                    SubmissionReviewHistory.reviewer_user_id == user_id,
                ),
            ),
            ("dự án đã tạo", Project.id, Project.created_by_user_id == user_id),
            (
                "phiên tải tệp dự án",
                ProjectUploadSession.id,
                ProjectUploadSession.created_by_user_id == user_id,
            ),
            (
                "lịch sử phân công dự án",
                ProjectAssignmentHistory.id,
                or_(
                    ProjectAssignmentHistory.from_user_id == user_id,
                    ProjectAssignmentHistory.to_user_id == user_id,
                    ProjectAssignmentHistory.changed_by_user_id == user_id,
                ),
            ),
            (
                "phân công bộ hồ sơ",
                DossierAssignment.id,
                or_(
                    DossierAssignment.user_id == user_id,
                    DossierAssignment.assigned_by_user_id == user_id,
                    DossierAssignment.ended_by_user_id == user_id,
                ),
            ),
            (
                "kết quả Check nhập liệu theo bộ hồ sơ",
                DossierEntryQcResult.id,
                or_(
                    DossierEntryQcResult.created_by_user_id == user_id,
                    DossierEntryQcResult.acknowledged_by_user_id == user_id,
                ),
            ),
            (
                "nhật ký xóa PDF",
                ProjectPdfDeletionAudit.id,
                ProjectPdfDeletionAudit.deleted_by_user_id == user_id,
            ),
            (
                "công của bản nhập đã xóa cùng PDF",
                RemovedWorkCredit.id,
                or_(
                    RemovedWorkCredit.input_user_id == user_id,
                    RemovedWorkCredit.assessed_input_user_id == user_id,
                    RemovedWorkCredit.reviewer_user_id == user_id,
                    RemovedWorkCredit.removed_by_user_id == user_id,
                ),
            ),
            (
                "nhật ký khóa tài khoản",
                UserLockEvent.id,
                or_(
                    UserLockEvent.user_id == user_id,
                    UserLockEvent.actor_user_id == user_id,
                ),
            ),
        )
        return [
            label
            for label, identity_column, condition in checks
            if self.session.query(identity_column).filter(condition).first() is not None
        ]

    def detach_references_and_delete(self, user: User) -> None:
        user_id = user.id
        self.session.query(UserLoginSession).filter(
            UserLoginSession.user_id == user_id
        ).delete(synchronize_session=False)
        self.session.query(SubmissionReviewSeen).filter(
            SubmissionReviewSeen.user_id == user_id
        ).delete(synchronize_session=False)
        self.session.query(SubmissionViewPresence).filter(
            SubmissionViewPresence.viewer_user_id == user_id
        ).delete(synchronize_session=False)
        self.session.query(SubmissionReviewAssignment).filter(
            SubmissionReviewAssignment.reviewer_user_id == user_id
        ).delete(synchronize_session=False)
        self.session.query(AssignedDocumentReviewAssignment).filter(
            AssignedDocumentReviewAssignment.reviewer_user_id == user_id
        ).delete(synchronize_session=False)
        self.session.query(ProjectMember).filter(
            ProjectMember.user_id == user_id
        ).delete(synchronize_session=False)
        self.session.query(AssignedDocument).filter(
            AssignedDocument.assigned_to_user_id == user_id
        ).update(
            {AssignedDocument.assigned_to_user_id: None},
            synchronize_session=False,
        )
        self.session.query(Submission).filter(
            Submission.created_by_user_id == user_id
        ).update(
            {Submission.created_by_user_id: None},
            synchronize_session=False,
        )
        self.session.query(ProjectCase).filter(
            ProjectCase.assigned_input_user_id == user_id
        ).update(
            {ProjectCase.assigned_input_user_id: None},
            synchronize_session=False,
        )
        self.session.query(ProjectCase).filter(
            ProjectCase.assigned_reviewer_user_id == user_id
        ).update(
            {ProjectCase.assigned_reviewer_user_id: None},
            synchronize_session=False,
        )
        self.delete(user)
