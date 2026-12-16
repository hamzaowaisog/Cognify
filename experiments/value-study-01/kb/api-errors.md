# API error responses

Every error response body has this shape:

```json
{"error": {"code": "<CODE>", "message": "<message>"}}
```

Defined codes and their messages:

| Code | Message |
|---|---|
| NOT_FOUND | The requested resource does not exist. |
| RATE_LIMITED | Too many requests. Retry later. |
| INVALID_INPUT | The request body is invalid. |
| INTERNAL | Something went wrong on our side. |

Unrecognised codes are reported as `UNKNOWN` with the message "Unknown error."
