"""A stand-in for Google, for the tests: the sign-in, the mailbox and the calendar, with switches for what can go wrong."""
import base64
import email
import email.policy
import json
import time
from urllib.parse import parse_qs

import httpx


class FakeGoogle:
    def __init__(self, address="lead@sprinto-test.com"):
        self.address, self.sent, self.inbox, self.asked, self.opened = address, [], [], [], []
        root = "https://www.googleapis.com/auth/"
        self.mail_scope, self.cal_scope = f"{root}gmail.send {root}gmail.readonly", f"{root}calendar.events.owned {root}calendar.freebusy"
        self.scope = f"openid {root}userinfo.email {self.mail_scope} {self.cal_scope}"
        self.events, self.busy, self.api_off, self.unreadable = {}, [], None, False
        self.signed_out = self.revoked = False
        self.fail_send = None  # an httpx exception class or a status code
        self.calendar_reads = 0
        self.n = 0x19000000

    def _id(self):
        self.n += 1
        return f"{self.n:x}"

    def _who(self):
        part = base64.urlsafe_b64encode(json.dumps({"email": self.address}).encode()).decode().rstrip("=")
        return f"head.{part}.signature"

    def _calendar(self, req, path):
        body = json.loads(req.content) if req.content else {}
        if self.api_off == "calendar":
            return httpx.Response(403, json={"error": {"message": "accessNotConfigured"}})
        if path == "freeBusy":
            self.calendar_reads += 1
            cid = body["items"][0]["id"]
            if self.unreadable:
                return httpx.Response(200, json={"calendars": {cid: {"errors": [{"reason": "notFound"}], "busy": []}}})
            mine = [{"start": e["start"]["dateTime"], "end": e["end"]["dateTime"]} for e in self.events.values() if e["status"] != "cancelled"]
            return httpx.Response(200, json={"calendars": {cid: {"busy": self.busy + mine}}})
        eid = path.split("/events")[1].strip("/")
        self.last_params = dict(req.url.params)
        if req.method == "POST":
            if body["id"] in self.events:
                return httpx.Response(409, json={})
            self.events[body["id"]] = {**body, "status": "confirmed", "hangoutLink": "https://meet.google.com/test"}
            return httpx.Response(200, json=self.events[body["id"]])
        if eid not in self.events:
            return httpx.Response(404, json={})
        if req.method == "DELETE":
            if self.events[eid]["status"] == "cancelled":
                return httpx.Response(410, json={})
            self.events[eid]["status"] = "cancelled"
            return httpx.Response(204)
        self.events[eid].update(body)
        return httpx.Response(200, json=self.events[eid])

    def receive(self, sender, body, subject="Re: hello", thread=None, at=None):
        raw = f"From: {sender}\r\nTo: {self.address}\r\nSubject: {subject}\r\nMessage-ID: <in{self.n}@mail>\r\n\r\n{body}\r\n".encode()
        self.inbox.append({"id": self._id(), "threadId": thread or self._id(), "raw": raw, "at": at or time.time(), "from": sender})
        return self.inbox[-1]["id"]

    def __call__(self, req: httpx.Request) -> httpx.Response:
        url, ok = req.url, lambda d: httpx.Response(200, json=d)
        if url.path == "/token":
            form = parse_qs(req.content.decode())
            if self.signed_out:
                return httpx.Response(400, json={"error": "invalid_grant"})
            new = form["grant_type"] == ["authorization_code"]
            return ok({"access_token": "ya29.test-access", "expires_in": 3600, "scope": self.scope, **({"refresh_token": "1//test-refresh-key", "id_token": self._who()} if new else {})})
        if url.path == "/revoke":
            self.revoked = True
            return ok({})
        assert req.headers["authorization"] == "Bearer ya29.test-access"
        if url.path.startswith("/calendar/v3/"):
            return self._calendar(req, url.path[len("/calendar/v3/"):])
        path = url.path.split("/users/me/")[1]
        if self.api_off == "gmail":
            return httpx.Response(403, json={"error": {"message": "accessNotConfigured"}})
        if path == "profile":
            return ok({"emailAddress": self.address})
        if path == "messages/send":
            if isinstance(self.fail_send, int):
                return httpx.Response(self.fail_send, json={"error": {"message": "no"}})
            if self.fail_send:
                raise self.fail_send("broken")
            body = json.loads(req.content)
            msg = email.message_from_bytes(base64.urlsafe_b64decode(body["raw"]), policy=email.policy.default)
            m = {"id": self._id(), "threadId": body.get("threadId") or self._id(), "msg": msg, "mid": f"<out{self.n}@mail.gmail.com>"}
            self.sent.append(m)
            return ok({"id": m["id"], "threadId": m["threadId"]})
        if path.startswith("threads/"):
            heads = [[{"name": "Message-ID", "value": m["mid"]}, {"name": "Subject", "value": m["msg"]["Subject"]}] for m in self.sent if m["threadId"] == path[8:]]
            return ok({"messages": [{"payload": {"headers": h}} for h in heads]}) if heads else httpx.Response(404, json={})
        if path == "messages":
            q = url.params["q"]
            self.asked.append(q)
            after, asked = int(q.split("after:")[1]), set(q.split("from:(")[1].split(")")[0].split(" OR "))  # an address, or a whole domain
            sender = lambda m: email.utils.parseaddr(m["from"])[1].lower()  # noqa: E731
            return ok({"messages": [{"id": m["id"]} for m in reversed(self.inbox) if m["at"] > after and {sender(m), sender(m).split("@")[-1]} & asked]})
        m = next(m for m in self.inbox if m["id"] == path.split("/")[1])
        self.opened.append(m["id"])
        return ok({"id": m["id"], "threadId": m["threadId"], "internalDate": str(int(m["at"] * 1000)), "raw": base64.urlsafe_b64encode(m["raw"]).decode().rstrip("=")})
