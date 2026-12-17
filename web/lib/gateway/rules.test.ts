import { describe, expect, it } from "vitest";

import { clientAddress, forwardedRequestHeaders, originAllowed, resolveTarget, returnedHeaders } from "./rules";

describe("resolveTarget: which API addresses the browser may reach", () => {
  it.each([
    [["cv"], "POST", "/api/cv"],
    [["cv", "0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b"], "GET", "/api/cv/0198a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b"],
    [["offers"], "POST", "/api/offers"],
    [["matches", "abc-123"], "GET", "/api/matches/abc-123"],
    [["quizzes", "abc", "events"], "GET", "/api/quizzes/abc/events"],
    [["quizzes", "abc", "items", "3", "report"], "POST", "/api/quizzes/abc/items/3/report"],
    [["me"], "GET", "/api/me"],
    [["me", "data"], "DELETE", "/api/me/data"],
    [["me", "all"], "DELETE", "/api/me/all"],
    [["me", "export"], "GET", "/api/me/export"],
    [["profile"], "GET", "/api/profile"],
    [["profile"], "PUT", "/api/profile"],
    [["applications"], "GET", "/api/applications"],
    [["applications"], "POST", "/api/applications"],
    [["applications", "stats"], "GET", "/api/applications/stats"],
    [["applications", "abc"], "PATCH", "/api/applications/abc"],
    [["applications", "abc"], "DELETE", "/api/applications/abc"],
    [["cv", "abc", "rewrites"], "POST", "/api/cv/abc/rewrites"],
    [["rewrites", "abc", "lines", "0"], "PATCH", "/api/rewrites/abc/lines/0"],
    [["rewrites", "abc"], "DELETE", "/api/rewrites/abc"],
  ])("lets %j through on %s", (segments, method, expected) => {
    expect(resolveTarget(segments, method)).toEqual({ ok: true, path: expected });
  });

  it.each([
    [[], "GET"],
    [["health"], "GET"],
    [["admin"], "GET"],
    [["me", "adopt"], "POST"], // only the server may take over a guest
    [["cv", ".."], "GET"],
    [["cv", "%2e%2e"], "GET"],
    [["cv", "a/b"], "GET"],
    [["cv", "a?b=1"], "GET"],
    [["cv", "a b"], "GET"],
    [["cv", ""], "GET"],
    [["a", "b", "c", "d", "e", "f", "g"], "GET"],
    [["cv"], "PUT"],
    [["cv"], "PATCH"],
    [["cv"], "TRACE"],
  ])("refuses %j on %s", (segments, method) => {
    expect(resolveTarget(segments, method)).toMatchObject({ ok: false });
  });

  it.each([
    [["cv"], "PUT"],
    [["offers", "abc"], "PATCH"],
    [["applications"], "PATCH"],
    [["applications"], "PUT"],
    [["applications", "abc"], "PUT"],
    [["applications"], "DELETE"],
    [["applications", "abc", "events"], "DELETE"],
    [["applications", "abc", "events"], "PATCH"],
    [["rewrites", "abc"], "PATCH"],
    [["rewrites", "abc", "lines", "0"], "DELETE"],
    [["letters"], "DELETE"],
    [["letters", "abc", "pdf"], "DELETE"],
    [["resumes"], "DELETE"],
    [["resumes", "score"], "PUT"],
    [["resumes", "import"], "DELETE"],
    [["cv", "abc", "rewrites"], "DELETE"],
    [["profile"], "PATCH"],
    [["profile"], "DELETE"],
    [["profile", "abc"], "PUT"],
    [["me", "data", "x"], "DELETE"],
    [["me", "export"], "DELETE"],
  ])("refuses %j on %s", (segments, method) => {
    expect(resolveTarget(segments, method)).toMatchObject({ ok: false, status: 405 });
  });

  it("only lets DELETE erase the data of the person, nothing else", () => {
    expect(resolveTarget(["cv", "abc"], "DELETE")).toMatchObject({ ok: false, status: 405 });
    expect(resolveTarget(["me"], "DELETE")).toMatchObject({ ok: false, status: 405 });
  });

  it("answers an address that is not allowed like one that does not exist", () => {
    expect(resolveTarget(["health"], "GET")).toEqual({ ok: false, status: 404, code: "not_found" });
  });
});

describe("originAllowed: what changes something must come from our own pages", () => {
  const site = "https://gethired.example";
  const h = (init: Record<string, string>) => new Headers(init);

  it("reads need nothing", () => {
    expect(originAllowed("GET", h({}), site)).toBe(true);
  });

  it("a change from our own page is allowed", () => {
    expect(originAllowed("POST", h({ origin: site }), site)).toBe(true);
    expect(originAllowed("DELETE", h({ origin: site, "sec-fetch-site": "same-origin" }), site)).toBe(true);
  });

  it.each([
    [{ origin: "https://evil.example" }],
    [{ origin: "null" }],
    [{}],
    [{ origin: site, "sec-fetch-site": "cross-site" }],
    [{ origin: site, "sec-fetch-site": "same-site" }],
    [{ origin: site + ".evil.example" }],
    [{ origin: "http://gethired.example" }],
  ])("a change with %j is refused", (headers) => {
    expect(originAllowed("POST", h(headers), site)).toBe(false);
  });
});

describe("forwardedRequestHeaders", () => {
  it("passes what the API needs and nothing else (no cookie, no authorization of the browser)", () => {
    const out = forwardedRequestHeaders(
      new Headers({
        "content-type": "multipart/form-data; boundary=x",
        accept: "text/event-stream",
        "last-event-id": "4",
        cookie: "session=secret",
        authorization: "Bearer forged",
        "x-forwarded-for": "6.6.6.6",
        "x-request-id": "forged",
      }),
      "TOKEN",
    );

    expect(Object.fromEntries(out)).toEqual({
      "content-type": "multipart/form-data; boundary=x",
      accept: "text/event-stream",
      "last-event-id": "4",
      authorization: "Bearer TOKEN",
    });
  });
});

describe("returnedHeaders", () => {
  it("returns the useful headers, rewrites Location, and keeps the API's private cache rules", () => {
    const out = returnedHeaders(
      new Headers({
        "content-type": "application/json",
        location: "/api/cv/abc",
        "retry-after": "12",
        "x-request-id": "r1",
        "cache-control": "no-store",
        server: "uvicorn",
        "set-cookie": "a=b",
      }),
    );

    expect(Object.fromEntries(out)).toEqual({
      "content-type": "application/json",
      location: "/backend/cv/abc",
      "retry-after": "12",
      "x-request-id": "r1",
      "cache-control": "no-store",
    });
  });
});

describe("clientAddress", () => {
  const h = (value: string) => new Headers({ "x-forwarded-for": value });

  it("is never sent unless the platform is trusted to write that header", () => {
    expect(clientAddress(h("203.0.113.7"), false)).toBeUndefined();
  });

  it("takes the first address of the list when trusted", () => {
    expect(clientAddress(h("203.0.113.7, 10.0.0.1"), true)).toBe("203.0.113.7");
  });

  it.each(["", "not an address", "1".repeat(80), "203.0.113.7;drop"])("ignores %j", (value) => {
    expect(clientAddress(h(value), true)).toBeUndefined();
  });

  it("accepts an IPv6 address", () => {
    expect(clientAddress(h("2001:db8::1"), true)).toBe("2001:db8::1");
  });
});
