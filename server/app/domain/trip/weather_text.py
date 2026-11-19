"""Texts of weather proposals, the push, and mountain safety, in the trip language (EN / RU)."""

from datetime import date

from app.domain.trip.types import Condition

_COND = {
    "en": {"clear": "Clear", "cloudy": "Cloudy", "rain": "Rain", "heat": "Heat", "frost": "Frost",
           "storm": "Storm"},
    "ru": {"clear": "ясно", "cloudy": "облачно", "rain": "дождь", "heat": "жара",
           "frost": "мороз", "storm": "шторм"},
}
_WEEKDAY = {
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "ru": ["в понедельник", "во вторник", "в среду", "в четверг", "в пятницу", "в субботу",
           "в воскресенье"],
}


def when(day: date | None, today: date | None, lang: str) -> str:
    """"Tomorrow" / "On Sunday" (RU: "Завтра" / "В воскресенье")."""
    lang = lang if lang in _WEEKDAY else "en"
    if day is not None and today is not None and (day - today).days == 1:
        return "Завтра" if lang == "ru" else "tomorrow"
    if day is None:
        return "В этот день" if lang == "ru" else "that day"
    name = _WEEKDAY[lang][day.weekday()]
    return name.capitalize() if lang == "ru" else f"on {name}"


def condition_title(cond: Condition, day: date | None, today: date | None, lang: str) -> str:
    """"Rain tomorrow" / "Завтра дождь"."""
    lang = lang if lang in _COND else "en"
    word = _COND[lang][cond.value]
    w = when(day, today, lang)
    return f"{w} {word}" if lang == "ru" else f"{word} {w}"


def swap_texts(lang: str, cond: Condition, day: date | None, today: date | None, a: int, b: int
               ) -> tuple[str, str]:
    """(title, body) of "swap day a and day b"; a and b are 1-based day numbers."""
    head = condition_title(cond, day, today, lang)
    if lang == "ru":
        return (
            f"{head} — поменять день {a} и день {b}?",
            f"Погода в день {a} хуже, чем была, когда мы собирали план. Если поменять дни "
            f"{a} и {b} местами, оба подойдут по погоде лучше. Пока вы не согласитесь, "
            "план не изменится.",
        )
    return (
        f"{head} — swap day {a} and day {b}?",
        f"The weather on day {a} got worse since your plan was made. Swapping days {a} and "
        f"{b} suits the weather of both days better. Nothing changes until you agree.",
    )


def remove_texts(lang: str, day: date | None, today: date | None, place: str) -> tuple[str, str]:
    w = when(day, today, lang)
    if lang == "ru":
        return (
            f"{w} шторм в горах — убрать поездку «{place}»?",
            "В шторм в горах опасно. Мы уберём поездку и соберём день из мест в городе. Пока вы "
            "не согласитесь, план не изменится.",
        )
    return (
        f"Storm in the mountains {w} — take “{place}” out of the plan?",
        "The mountains are dangerous in a storm. We would take the trip out and fill the day with "
        "places in the city. Nothing changes until you agree.",
    )


def indoor_texts(lang: str, outdoor: str, indoor: str, minutes: int) -> tuple[str, str]:
    if lang == "ru":
        return (
            f"Идёт дождь — вместо «{outdoor}» зайти в «{indoor}»?",
            f"Это помещение, до него примерно {minutes} минут. Пока вы не согласитесь, план не "
            "изменится.",
        )
    return (
        f"It is raining — visit “{indoor}” instead of “{outdoor}”?",
        f"It is indoors, about {minutes} minutes away. Nothing changes until you agree.",
    )


def push_swap(lang: str, cond: Condition, day: date | None, today: date | None, a: int, b: int
              ) -> tuple[str, str]:
    title, _ = swap_texts(lang, cond, day, today, a, b)
    return ("JoL", title)


def push_remove(lang: str, day: date | None, today: date | None, place: str) -> tuple[str, str]:
    title, _ = remove_texts(lang, day, today, place)
    return ("JoL", title)


SAFETY = {
    "en": {
        "storm": "A thunderstorm is forecast. Do not go to the mountains.",
        "wind": "Strong wind: cable cars may stop and open ridges are dangerous.",
        "cold": "Severe cold at altitude. Dress warmly and keep trips short.",
        "wet": "Wet or snowy weather: trails are slippery. Wear shoes with grip.",
    },
    "ru": {
        "storm": "Обещают грозу. В горы лучше не ехать.",
        "wind": "Сильный ветер: канатки могут остановиться, на открытых гребнях опасно.",
        "cold": "На высоте очень холодно. Тепло оденьтесь и не задерживайтесь.",
        "wet": "Дождь или снег: тропы скользкие. Нужна обувь с хорошим протектором.",
    },
}


def safety_text(code: str, lang: str) -> str:
    table = SAFETY.get(lang, SAFETY["en"])
    return table.get(code, code)
