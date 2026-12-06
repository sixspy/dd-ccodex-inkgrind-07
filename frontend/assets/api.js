(function (global) {
  const TOKEN_KEY = "inkgrind_token";

  function getToken() {
    return localStorage.getItem(TOKEN_KEY) || "";
  }

  function setToken(t) {
    if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  }

  async function request(path, options) {
    const opts = options || {};
    const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    const token = getToken();
    if (token) headers.Authorization = "Bearer " + token;
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    let data = null;
    const text = await res.text();
    try {
      data = text ? JSON.parse(text) : null;
    } catch (e) {
      data = { detail: text };
    }
    if (!res.ok) {
      const msg = (data && (data.detail || data.message)) || res.statusText;
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return data;
  }

  const api = {
    getToken,
    setToken,
    login(username, password) {
      return request("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
    },
    logout() {
      return request("/api/auth/logout", { method: "POST" });
    },
    me() {
      return request("/api/auth/me");
    },
    board() {
      return request("/api/board");
    },
    lots(column) {
      const q = column ? "?column=" + encodeURIComponent(column) : "";
      return request("/api/lots" + q);
    },
    lot(id) {
      return request("/api/lots/" + id);
    },
    createLot(payload) {
      return request("/api/lots", { method: "POST", body: JSON.stringify(payload) });
    },
    advanceLot(id) {
      return request("/api/lots/" + id + "/advance", { method: "POST", body: "{}" });
    },
    fineness(id, hegman) {
      return request("/api/lots/" + id + "/fineness", {
        method: "POST",
        body: JSON.stringify({ hegman }),
      });
    },
    releaseStamp(id) {
      return request("/api/lots/" + id + "/release-stamp", { method: "POST" });
    },
    patchHue(id, hue) {
      return request("/api/lots/" + id + "/hue", {
        method: "PATCH",
        body: JSON.stringify(hue),
      });
    },
    kettles() {
      return request("/api/kettles");
    },
    kettle(kettleNo) {
      return request("/api/kettles/" + encodeURIComponent(kettleNo));
    },
    feed(kettleNo, payload) {
      return request("/api/kettles/" + kettleNo + "/feed", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    compareSwatch(payload) {
      return request("/api/lab/swatch", { method: "POST", body: JSON.stringify(payload) });
    },
    lockFormula(lotId) {
      return request("/api/lab/lock-formula", {
        method: "POST",
        body: JSON.stringify({ lot_id: lotId }),
      });
    },
    palette() {
      return request("/api/lab/palette");
    },
    viscosity(payload) {
      return request("/api/viscosity/reading", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    dispatchQueue() {
      return request("/api/dispatch/queue");
    },
    markRetail(payload) {
      return request("/api/dispatch/mark-retail", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    reportSummary() {
      return request("/api/reports/summary");
    },
    washComplete(kettleNo) {
      return request("/api/wash/complete", {
        method: "POST",
        body: JSON.stringify({ kettle_no: kettleNo, passed: true }),
      });
    },
  };

  global.InkApi = api;
})(window);