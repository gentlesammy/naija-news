"""Shared public HTTP response documentation; 304 deliberately has no JSON body."""

PUBLIC_CACHE_HEADERS = {
    "ETag": {"schema": {"type": "string"}, "description": "Weak public representation validator"},
    "Cache-Control": {
        "schema": {"type": "string"},
        "description": (
            "public, max-age=60, must-revalidate; shorter for story/cursor deadlines; "
            "no-store on uncertainty"
        ),
    },
    "Age": {
        "schema": {"type": "integer", "minimum": 0},
        "description": "Original representation age in seconds; cache hits never reset it",
    },
    "Expires": {"schema": {"type": "string"}, "description": "Absolute representation deadline"},
    "Date": {
        "schema": {"type": "string"},
        "description": "HTTP response time; Age retains materialization age",
    },
    "Vary": {"schema": {"type": "string"}, "description": "Includes Origin"},
    "X-Request-ID": {"schema": {"type": "string"}},
}

NO_STORE_HEADERS = {
    "Cache-Control": {
        "schema": {"type": "string", "enum": ["no-store"]},
        "description": "Health, polling, and problem responses are never shared",
    }
}

RETRY_PROBLEM_HEADERS = {
    **NO_STORE_HEADERS,
    "Retry-After": {
        "schema": {"type": "integer", "minimum": 1},
        "description": "Seconds until quota reset (429), or retry delay (503; limiter outage: 5)",
    },
    "X-Request-ID": {"schema": {"type": "string"}},
}
