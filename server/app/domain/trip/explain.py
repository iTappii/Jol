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
