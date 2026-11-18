from sqladmin import ModelView
from starlette.requests import Request

from app.admin.auth import is_admin
from app.models import User


class UserAdmin(ModelView, model=User):
    name = "User"
    name_plural = "Users"
    icon = "fa-solid fa-user"
    category = "Accounts"

    column_list = [User.email, User.role, User.language, User.currency, User.is_active,
                   User.created_at]
    column_searchable_list = [User.email]
    column_sortable_list = [User.created_at, User.role]
    column_default_sort = (User.created_at, True)
    # Passwords are set with `python -m app.cli create-staff`, never through the form.
    form_excluded_columns = [User.password_hash, User.apns_token, User.created_at,
                             User.updated_at]
    can_export = False

    def is_accessible(self, request: Request) -> bool:
        return is_admin(request)


ADMIN_VIEWS: list[type[ModelView]] = [UserAdmin]
