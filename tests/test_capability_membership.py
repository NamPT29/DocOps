"""XH9d: thành viên nhóm nhập / kiểm tra được vào trang nhập / kiểm tra để tự xin bộ hồ sơ.

Từ XH3/XH4 không còn giao sẵn văn bản; trước XH9d cờ can_input / can_review chỉ đúng khi đã được giao văn bản hoặc đã nhập,
nên nhân viên mới bị ẩn tab, không thấy nút "Xin hồ sơ mới" / "Xin hồ sơ để kiểm" (gặp khi tập dượt demo 07/12/2026).
"""

import pytest
from fastapi import HTTPException

from server.models import Project, ProjectMember, Template, User
from server.routers import auth


def _user(db, username):
    user = User(username=username, password="x", role="user", full_name=username, account_type="staff")
    db.add(user)
    db.flush()
    return user


def _project(db, admin, name):
    template = Template(name=f"T-{name}", filename=f"{name}.xlsx")
    db.add(template)
    db.flush()
    project = Project(name=name, root_folder_name=name, template_id=template.id, template_name_snapshot="T",
                      template_filename_snapshot="t.xlsx", case_level=1, report_mode="pdf",
                      created_by_user_id=admin.id)
    db.add(project)
    db.flush()
    return project


def _actor(user):
    return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role,
            "session_id": "s"}


def _flags(db, user):
    me = auth.api_get_me(current_user=_actor(user), db=db)["user"]
    listed = {row["id"]: row for row in auth.api_get_users(current_user=_actor(admin_of(db)), db=db)["data"]}[user.id]
    assert (listed["can_input"], listed["can_review"]) == (me["can_input"], me["can_review"]), "/users khớp /me"
    return me["can_input"], me["can_review"]


def admin_of(db):
    return db.query(User).filter_by(username="admin-xh9d").one()


@pytest.fixture()
def world(db):
    admin = User(username="admin-xh9d", password="x", role="admin", full_name="Quản trị")
    db.add(admin)
    db.flush()
    world = {
        "admin": admin,
        "nhap": _user(db, "nhap-moi"),
        "kiem": _user(db, "kiem-moi"),
        "ngoai": _user(db, "khong-thuoc-nhom"),
        "a": _project(db, admin, "A"),
        "b": _project(db, admin, "B"),
    }
    db.add_all([
        ProjectMember(project_id=world["a"].id, user_id=world["nhap"].id, member_role="input"),
        ProjectMember(project_id=world["a"].id, user_id=world["kiem"].id, member_role="reviewer"),
    ])
    db.commit()
    return world


def test_new_group_members_see_their_tabs_without_any_assignment(db, world):
    assert _flags(db, world["nhap"]) == (True, False)
    assert _flags(db, world["kiem"]) == (False, True)
    assert _flags(db, world["ngoai"]) == (False, False), "không thuộc nhóm nào, chưa được giao: vẫn ẩn"
    # Qua được cổng quyền của API nhập / kiểm (như khi bấm Xin hồ sơ mới, Xin hồ sơ để kiểm).
    assert auth.get_input_user(current_user=_actor(world["nhap"]), db=db)["can_input"] is True
    assert auth.get_reviewer_user(current_user=_actor(world["kiem"]), db=db)["can_review"] is True
    with pytest.raises(HTTPException) as denied:
        auth.get_input_user(current_user=_actor(world["kiem"]), db=db)
    assert denied.value.status_code == 403


def test_inactive_membership_gives_nothing_and_any_project_counts(db, world):
    member = db.query(ProjectMember).filter_by(user_id=world["nhap"].id).one()
    member.is_active = False
    db.commit()
    assert _flags(db, world["nhap"]) == (False, False), "bị bỏ khỏi nhóm thì mất tab"
    # Thuộc nhóm ở dự án khác vẫn được.
    db.add(ProjectMember(project_id=world["b"].id, user_id=world["nhap"].id, member_role="input"))
    db.commit()
    assert _flags(db, world["nhap"]) == (True, False)
