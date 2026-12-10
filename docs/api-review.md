# API review

Reviewed on 2026-11-07 against Garmin's [Swagger docs](https://developer.garmin.com/gc-developer-program/personal/swagger-docs/). The extracted OpenAPI 3.0.1 snapshot is saved as `garmin-personal-api.openapi.json` beside this file; its API version is 1.0.0.

The Personal API is intended for your own account. Create a key in Garmin Connect and exchange it using `POST /personalapitoken-service/personal-api/personal-api-key/token` with `Authorization: ApiKey <key>`. Data calls use a bearer token. Tokens last up to 24 hours; refresh tokens are unsupported. Keys have a chosen expiry and are shown only once. Sources: [Personal API guide](https://developer.garmin.com/gc-developer-program/personal/personal-api/), [FAQ](https://developer.garmin.com/gc-developer-program/personal/personal-faq/).

Relevant documented GET routes:

| Route | Use |
| --- | --- |
| `/activitylist-service/activities/search/activities` | Activity history, with offsets and filters |
| `/activity-service/activity/{activityId}` | Full summary |
| `/activity-service/activity/{activityId}/workouts` | Associated workout definitions |
| `/download-service/files/activity/{activityId}` | Original ZIP archive |

Completed exercise sessions are activities; associated workout definitions can be absent. Detailed recorded samples should be obtained from the original activity files.

The workspace depends on [Garmin's Python client](https://github.com/garmin/connect-personal-api-python) rather than implementing authentication itself. The local CLI adds pagination, exports and resumable optional downloads. SDK source confirms that the token response is plain JWT text and that its cache checks token expiry.

No numeric request quota was found in the reviewed Swagger schema or FAQ. Downloads use sequential requests, with bounded retries for transient failures. This is a pull workflow; no webhook setup is needed.
