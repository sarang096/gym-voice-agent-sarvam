"""What an owner reads when something they typed isn't right.

The checks themselves sit on the models in routes.py. On their own they answer in words for programmers, such as
"String should match pattern". Here each one becomes a plain sentence, sorted by field, so the website can show it
right under the box it is about."""
from fastapi import HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

# What a field is called in a sentence, where its own name wouldn't read well
NAMES = {
    "body": "the form", "phone": "the mobile number", "plan_id": "the plan", "expiry_date": "the end date",
    "visits_last_30_days": "the number of visits", "duration_days": "the length in days",
    "max_discount_pct": "the discount", "runs_for_days": "the number of days",
    "call_start_hour": "the start of calling hours", "call_end_hour": "the end of calling hours",
    "allowed_weekdays": "the calling days", "days_before_expiry": "the number of days before a plan ends",
    "days_after_expiry": "the number of days after a plan ended", "max_attempts": "the number of tries",
    "min_gap_hours": "the number of hours between two contacts", "max_callbacks": "the number of callbacks",
    "max_concurrent_calls": "the number of calls at the same time",
}

WHOLE_NUMBER = "{Name} has to be a whole number."
# One sentence for each kind of problem, by the name Pydantic gives it
SENTENCES = {
    "string_too_short": "{Name} needs at least {min_length} characters.",
    "string_too_long": "{Name} can have at most {max_length} characters.",
    "greater_than_equal": "{Name} can't be less than {ge:,}.",
    "less_than_equal": "{Name} can't be more than {le:,}.",
    "int_from_float": WHOLE_NUMBER, "int_parsing": WHOLE_NUMBER, "int_type": WHOLE_NUMBER,
    "date_from_datetime_parsing": "Check {name}, and write the year in full, such as 2027.",
}


def _sentence(field: str, problem: dict) -> str:
    details = problem.get("ctx", {})
    if problem["type"] == "value_error":  # one of our own checks, which brings its own sentence
        return str(details["error"])
    name = NAMES.get(field, f"the {field.replace('_', ' ')}")
    empty = problem["type"] == "missing" or problem["input"] in (None, "")
    text = "Fill in {name}." if empty else SENTENCES.get(problem["type"], "Check {name}.")
    return text.format(name=name, Name=name[0].upper() + name[1:], **details)


async def wrong_input(request: Request, exc: RequestValidationError):
    if not request.url.path.startswith("/api/"):  # the agent and the webhooks are programs, so they keep the details
        return await request_validation_exception_handler(request, exc)
    fields = {}
    for problem in exc.errors():
        where, *names = problem["loc"]
        if where == "path":  # an address like /members/abc
            return JSONResponse({"detail": "There's nothing at this address."}, 404)
        field = next((n for n in names if isinstance(n, str)), "body")
        fields.setdefault(field, _sentence(field, problem))
    return JSONResponse({"detail": {"fields": fields}}, 422)


def on_field(status: int, field: str, sentence: str) -> HTTPException:
    """A problem with one field that only the database can tell, such as a number that is already on the list."""
    return HTTPException(status, {"fields": {field: sentence}})
