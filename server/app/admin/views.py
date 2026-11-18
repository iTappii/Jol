from markupsafe import Markup
from sqladmin import ModelView
from starlette.requests import Request
from wtforms.validators import NumberRange, Optional

from app.admin.auth import is_admin
from app.admin.fields import CommaListField, LineListField, validate_opening_hours
from app.models import Dish, Place, User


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


def _completeness(model: Place, _attr: str) -> Markup:
    missing = model.missing_fields()
    if not missing:
        return Markup('<span class="badge bg-success">complete</span>')
    return Markup('<span class="badge bg-warning text-dark" title="{}">{} missing</span>').format(
        ", ".join(missing), len(missing)
    )


class PlaceAdmin(ModelView, model=Place):
    """Editorial work on ~150 places (phase 1): bilingual texts, segment, weather type,
    price, hours, visit duration, altitude, remoteness, tags, photos, dishes."""

    name = "Place"
    name_plural = "Places"
    icon = "fa-solid fa-location-dot"
    category = "Content"
    page_size = 50

    column_list = [Place.id, Place.name_ru, Place.name_en, Place.category, Place.weather_type,
                   Place.segment, Place.is_day_trip, Place.is_published, "completeness",
                   Place.updated_at]
    column_formatters = {"completeness": _completeness}
    column_searchable_list = [Place.name_ru, Place.name_en, Place.slug]
    column_sortable_list = [Place.id, Place.name_ru, Place.category, Place.updated_at,
                            Place.is_published]
    column_default_sort = (Place.updated_at, True)
    column_details_exclude_list = [Place.location]

    form_excluded_columns = [Place.location, Place.created_at, Place.updated_at]
    form_overrides = {"tags": CommaListField, "photo_urls": LineListField}
    form_args = {
        "opening_hours": {"validators": [Optional(), validate_opening_hours],
                          "description": "OSM syntax: Mo-Fr 09:00-18:00; Sa,Su 10:00-16:00"},
        "lat": {"validators": [NumberRange(-90, 90)]},
        "lon": {"validators": [NumberRange(-180, 180)]},
        "remoteness": {"validators": [Optional(), NumberRange(0, 1)],
                       "description": "0 = in the city, 1 = far from roads and villages"},
        "rating": {"validators": [Optional(), NumberRange(0, 5)]},
        "avg_check_kzt": {"description": "Typical spend per person, ₸ (food or visit)"},
        "entry_price_kzt": {"description": "Ticket price, ₸; 0 = free"},
        "visit_duration_min": {"validators": [Optional(), NumberRange(5, 24 * 60)]},
        "tags": {"description": "Comma-separated: nature, history, food, nightlife, family…"},
        "photo_urls": {"description": "One per line: https://… or a key in the S3 bucket"},
        "is_day_trip": {"description": "Takes a whole day (Charyn, Kolsai…)"},
        "is_published": {"description": "Only published places reach the app"},
    }
    form_ajax_refs = {"dishes": {"fields": ("name_ru", "name_en"), "order_by": "name_en"}}


class DishAdmin(ModelView, model=Dish):
    name = "Dish"
    name_plural = "Dishes"
    icon = "fa-solid fa-bowl-food"
    category = "Content"

    column_list = [Dish.id, Dish.slug, Dish.name_ru, Dish.name_en]
    column_searchable_list = [Dish.name_ru, Dish.name_en, Dish.slug]
    form_ajax_refs = {"places": {"fields": ("name_ru", "name_en"), "order_by": "name_ru"}}


ADMIN_VIEWS: list[type[ModelView]] = [PlaceAdmin, DishAdmin, UserAdmin]
