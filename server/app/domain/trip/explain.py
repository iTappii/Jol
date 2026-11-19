"""Short "why this place today" texts (SSOT §4 step 10).

Templates for now. An LLM can later write nicer sentences by implementing `Explainer`; it is
only ever given the reason code and parameters, so it cannot add places or change the plan.
"""

from typing import Protocol

from app.domain.trip.types import Reason

STYLE_NAMES = {
    "en": {
        "nature": "nature",
        "city": "city life",
        "food": "food",
        "history": "history",
        "nightlife": "nightlife",
        "quiet": "quiet places",
    },
    "ru": {
        "nature": "природа",
        "city": "город",
        "food": "еда",
        "history": "история",
        "nightlife": "ночная жизнь",
        "quiet": "тихие места",
    },
}

TEMPLATES = {
    "en": {
        "wish": "You asked for this place.",
        "dish": "Serves {dish}, which you wanted to try.",
        "excursion": "A full-day trip, placed on a day with good conditions.",
        "weather_clear": "Clear weather: a good day to be outside.",
        "weather_rain": "Rain is likely, so this is a good indoor stop.",
        "weather_heat": "Hot day: a comfortable indoor stop.",
        "weather_frost": "Frosty day: warm and indoors.",
        "interest": "Matches your interest in {style}.",
        "top_rated": "One of the best-rated places in town.",
        "meal_lunch": "Lunch close to your other stops.",
        "meal_dinner": "Dinner close to your other stops.",
        "popular": "A popular place that fits your budget.",
        "manual": "You chose this place.",
        "segment": "Picked to match the budget level you chose for this day.",
    },
    "ru": {
        "wish": "Вы хотели сюда попасть.",
        "dish": "Здесь подают {dish}, который вы хотели попробовать.",
        "excursion": "Поездка на целый день, поставлена на день с хорошими условиями.",
        "weather_clear": "Ясная погода: хороший день для прогулки на улице.",
        "weather_rain": "Скорее всего будет дождь, поэтому — хорошая остановка в помещении.",
        "weather_heat": "Жаркий день: приятно провести время в помещении.",
        "weather_frost": "Морозный день: тепло и в помещении.",
        "interest": "Подходит под ваш интерес: {style}.",
        "top_rated": "Одно из лучших мест города по оценкам.",
        "meal_lunch": "Обед рядом с остальными точками дня.",
        "meal_dinner": "Ужин рядом с остальными точками дня.",
        "popular": "Популярное место, подходящее под ваш бюджет.",
        "manual": "Вы выбрали это место.",
        "segment": "Подобрано под уровень бюджета, который вы выбрали для этого дня.",
    },
}

THEMES = {
    "en": {
        "excursion": "Day trip",
        "mountains": "Mountains",
        "nature": "Nature",
        "history": "History and culture",
        "city": "City walk",
        "food": "Food day",
        "rainy": "Rainy-day plan",
        "mixed": "Mixed day",
    },
    "ru": {
        "excursion": "Поездка на день",
        "mountains": "Горы",
        "nature": "Природа",
        "history": "История и культура",
        "city": "Прогулка по городу",
        "food": "Гастро-день",
        "rainy": "План на дождливый день",
        "mixed": "Разный день",
    },
}


class Explainer(Protocol):
    def explain(self, reason: Reason, lang: str, *, dish_names: dict[int, str]) -> str: ...


class TemplateExplainer:
    def explain(
        self, reason: Reason, lang: str, *, dish_names: dict[int, str] | None = None
    ) -> str:
        lang = lang if lang in TEMPLATES else "en"
        template = TEMPLATES[lang].get(reason.code) or TEMPLATES[lang]["popular"]
        params = dict(reason.params)
        if "dish_id" in params:
            params["dish"] = (dish_names or {}).get(int(params["dish_id"]), "")
        if "style" in params:
            params["style"] = STYLE_NAMES[lang].get(str(params["style"]), str(params["style"]))
        try:
            return template.format(**params)
        except KeyError:
            return TEMPLATES[lang]["popular"]


def theme_label(code: str, lang: str) -> str:
    table = THEMES.get(lang, THEMES["en"])
    return table.get(code, table["mixed"])


UNPLACED = {
    "en": {
        "trip_too_short": "A full-day trip needs at least 3 days (not the first or last day).",
        "no_excursion_day": "No free middle day left for another day trip.",
        "closed": "It is closed on the days when it would fit.",
        "no_capacity": "Your days are already full.",
        "no_time": "It did not fit into the day's schedule.",
        "no_place_for_dish": "We do not have a place serving this dish yet.",
        "no_meal_slot": "No free lunch or dinner slot at a place that serves it.",
        "not_available": "This place is not available.",
        "removed": "You took it out of the plan.",
        "bad_weather": "A storm is forecast on every day this trip could take.",
    },
    "ru": {
        "trip_too_short": (
            "Для поездки на целый день нужно минимум 3 дня (не первый и не последний)."
        ),
        "no_excursion_day": "Не осталось свободного среднего дня для ещё одной поездки.",
        "closed": "В дни, когда оно подошло бы, оно закрыто.",
        "no_capacity": "Дни уже заполнены.",
        "no_time": "Не поместилось в расписание дня.",
        "no_place_for_dish": "Пока нет места, где подают это блюдо.",
        "no_meal_slot": "Нет свободного обеда или ужина там, где его подают.",
        "not_available": "Это место недоступно.",
        "removed": "Вы убрали это из плана.",
        "bad_weather": "На все дни, когда эта поездка подошла бы, обещают шторм.",
    },
}

WARNINGS = {
    "en": {
        "day_over_budget": "Day {day_no} is about {spend} ₸ against a {budget} ₸ budget.",
        "trip_over_budget": "The plan costs about {spend} ₸ against a {budget} ₸ budget.",
        "overnight_needed": "This trip needs a night near the place; a guesthouse is included.",
        "forecast_unavailable": "The weather forecast was unavailable; typical weather is used.",
        "stay_not_found": "We could not find your address; the plan starts from the city centre.",
        "lodging_exceeds_budget": "Lodging costs more than your budget; the plan uses Economy.",
        "links_not_supported": "Booking links are not read yet; please type the address.",
        "excursion_storm": "A storm is forecast for the mountain trip on day {day_no}. We "
        "suggest taking it out of the plan.",
    },
    "ru": {
        "day_over_budget": "День {day_no}: около {spend} ₸ при бюджете {budget} ₸.",
        "trip_over_budget": "План стоит около {spend} ₸ при бюджете {budget} ₸.",
        "overnight_needed": "Для этой поездки нужна ночёвка рядом; гостевой дом учтён.",
        "forecast_unavailable": "Прогноз погоды недоступен, использована типичная погода.",
        "stay_not_found": "Не нашли ваш адрес; план строится от центра города.",
        "lodging_exceeds_budget": "Жильё стоит дороже бюджета; в плане сегмент «Эконом».",
        "links_not_supported": "Ссылки на бронирование пока не читаем; введите адрес.",
        "excursion_storm": "На день {day_no} обещают шторм в горах, где запланирована поездка. "
        "Предлагаем убрать её из плана.",
    },
}


def unplaced_text(code: str, lang: str) -> str:
    table = UNPLACED.get(lang, UNPLACED["en"])
    return table.get(code, table["no_time"])


def warning_text(code: str, params: dict, lang: str) -> str:
    table = WARNINGS.get(lang, WARNINGS["en"])
    template = table.get(code, code)
    data = {**params, "day_no": int(params.get("day", 0)) + 1}
    for key in ("spend", "budget"):
        if f"{key}_kzt" in data:
            data[key] = f"{int(data[key + '_kzt']):,}".replace(",", " ")
    try:
        return template.format(**data)
    except (KeyError, ValueError):
        return template


#: Why an edit was refused (HTTP 422), in the trip language. Codes are stable: the app keys on them.
EDIT_ERRORS = {
    "en": {
        "does_not_fit": "That does not fit into the day. Pick another day or another way to get "
        "there.",
        "duplicate": "This place is already in your plan.",
        "no_meal_slot": "This day already has its lunch and dinner.",
        "day_trip_not_addable": "Day trips cannot be added to a day; they take a whole day.",
        "excursion_locked": "The day trip itself cannot be moved or replaced here.",
        "kind_mismatch": "A restaurant can only be replaced by a restaurant, and a sight by a "
        "sight.",
        "item_done": "This stop is already marked as visited or skipped.",
        "not_found": "That stop or day is no longer in your plan.",
        "bad_request": "This change is not allowed.",
        "version_conflict": "The plan was changed on another device. Your change was not applied.",
        "swap_not_allowed": "A day that follows a night away cannot be swapped.",
        "proposal_stale": "The plan has changed since this suggestion was made.",
        "proposal_gone": "This suggestion is no longer available.",
    },
    "ru": {
        "does_not_fit": "Это не помещается в день. Выберите другой день или другой способ "
        "добраться.",
        "duplicate": "Это место уже есть в вашем плане.",
        "no_meal_slot": "В этом дне уже есть обед и ужин.",
        "day_trip_not_addable": "Поездки на целый день нельзя добавить в обычный день.",
        "excursion_locked": "Саму поездку на день здесь нельзя перенести или заменить.",
        "kind_mismatch": "Ресторан можно заменить только рестораном, а достопримечательность — "
        "достопримечательностью.",
        "item_done": "Эта точка уже отмечена как посещённая или пропущенная.",
        "not_found": "Этой точки или дня больше нет в плане.",
        "bad_request": "Такое изменение недопустимо.",
        "version_conflict": "План изменили на другом устройстве. Ваша правка не применена.",
        "swap_not_allowed": "День после ночёвки в другом месте поменять нельзя.",
        "proposal_stale": "План изменился с тех пор, как мы сделали это предложение.",
        "proposal_gone": "Это предложение больше недоступно.",
    },
}


def edit_error_text(code: str, lang: str) -> str:
    table = EDIT_ERRORS.get(lang, EDIT_ERRORS["en"])
    return table.get(code, table["bad_request"])
