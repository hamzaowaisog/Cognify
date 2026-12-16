# Partner gateway (v1) error responses

The legacy partner gateway, used only by two resellers, wraps failures differently from the main API. When something fails it sends back:

```json
{"status": "error", "errorCode": "<CODE>", "detail": "<text>"}
```

Codes: NOT_FOUND, THROTTLED, BAD_REQUEST, INTERNAL. Any code the gateway does not know is mapped to INTERNAL with the detail "Unexpected failure."

The main API does not use this shape.
