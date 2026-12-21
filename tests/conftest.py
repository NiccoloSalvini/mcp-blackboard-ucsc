from urllib.parse import urlencode

import httpx
import pytest

from bb_mcp import client


class FakeBlackboard:
    """A course on a fake Learn server, behind the real httpx stack.

    Pages the way Learn did for _170037_1 on 16 December 2026: `limit` rows
    from `offset`, and a `nextPage` link that carries the whole query
    (fields, limit, expand, offset). A request with no query at all gets
    every row in one go, without the expanded user: that is what Learn
    answered when the follow-up request lost its query string.
    """

    PAGE = "/learn/api/public"

    def __init__(self, n_students: int = 104, course: str = "_1_1", column: str = "_c_1"):
        self.course, self.column = course, column
        self.members = [{"userId": "_0_1", "courseRoleId": "Instructor",
                         "user": {"name": {"given": "Niccolò", "family": "Salvini"}}}]
        for i in range(1, n_students + 1):
            self.members.append({"userId": f"_{i}_1", "courseRoleId": "Student",
                                 "user": {"name": {"given": f"Given{i}", "family": f"Family{i}"},
                                          "studentId": f"{4000000 + i}",
                                          "contact": {"email": f"s{i}@icatt.it"}}})
        self.grades = [{"userId": f"_{i}_1", "status": "Graded", "displayGrade": {"score": float(i % 31)}}
                       for i in range(1, n_students + 1)]
        self.urls: list[httpx.URL] = []

    def _page(self, request: httpx.Request, rows: list[dict]) -> httpx.Response:
        q = dict(request.url.params)
        if not q:
            return httpx.Response(200, json={"results": [{k: v for k, v in r.items() if k != "user"}
                                                         for r in rows]})
        offset, limit = int(q.get("offset", 0)), int(q.get("limit", 100))
        if q.get("expand") != "user":
            rows = [{k: v for k, v in r.items() if k != "user"} for r in rows]
        body: dict = {"results": rows[offset:offset + limit]}
        if offset + limit < len(rows):
            nxt = {**q, "offset": str(offset + limit)}
            body["paging"] = {"nextPage": f"{self.PAGE}{request.url.path[len(self.PAGE):]}?{urlencode(nxt)}"}
        return httpx.Response(200, json=body)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.urls.append(request.url)
        path = request.url.path[len(self.PAGE):]
        if path == "/v1/oauth2/token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        if path == f"/v1/courses/{self.course}/users":
            return self._page(request, self.members)
        if path == f"/v2/courses/{self.course}/gradebook/columns/{self.column}/users":
            return self._page(request, self.grades)
        if path == f"/v2/courses/{self.course}/gradebook/columns/{self.column}":
            return httpx.Response(200, json={"id": self.column, "name": "Mock", "score": {"possible": 30}})
        return httpx.Response(404, json={"message": "not in the fake"})


@pytest.fixture
def fake_blackboard(monkeypatch):
    bb = FakeBlackboard()
    real = httpx.AsyncClient
    monkeypatch.setattr(client, "BASE_URL", "https://bb.test")
    monkeypatch.setattr(client, "API", "https://bb.test/learn/api/public")
    monkeypatch.setattr(client, "APP_KEY", "k")
    monkeypatch.setattr(client, "APP_SECRET", "s")
    monkeypatch.setattr(client, "_token", None)
    monkeypatch.setattr(client, "_token_expires_at", 0.0)
    monkeypatch.setattr(client.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(bb.handler), **kw))
    return bb
