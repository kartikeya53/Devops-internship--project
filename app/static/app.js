let token = "";
const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  const headers = { "content-type": "application/json", ...(options.headers || {}) };
  if (token) headers.authorization = "Bearer " + token;
  const res = await fetch(path, { ...options, headers });
  const body = await res.json();
  if (!res.ok) throw new Error(res.status + " " + body.detail);
  return body;
}

async function showCredits() {
  const me = await api("/api/me");
  $("credits").textContent = `Balance ${me.credits_balance}, reserved ${me.credits_reserved}`;
}

$("login").onsubmit = async (e) => {
  e.preventDefault();
  try {
    token = (await api("/api/login", { method: "POST",
      body: JSON.stringify({ email: $("email").value, password: $("password").value }) })).token;
    $("gen").hidden = false;
    await showCredits();
  } catch (err) { $("out").textContent = err.message; }
};

$("gen").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const { job_id } = await api("/api/generate", { method: "POST",
      headers: { "idempotency-key": crypto.randomUUID() },
      body: JSON.stringify({ prompt: $("prompt").value }) });
    const poll = async () => {
      const job = await api("/api/jobs/" + job_id);
      $("out").textContent = JSON.stringify(job, null, 2);
      await showCredits();
      if (job.status === "queued" || job.status === "running") setTimeout(poll, 3000);
    };
    await poll();
  } catch (err) { $("out").textContent = err.message; }
};
