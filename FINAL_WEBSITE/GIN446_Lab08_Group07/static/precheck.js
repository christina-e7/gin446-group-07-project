// Optional comfort: check a few fields in the browser BEFORE sending.
// The rules MIRROR validators.py, but the server still checks everything.
const RULES = {
  student_id: { test: (v) => /^\d{9}$/.test(v), msg: "Student ID must be exactly 9 digits." },
  email: { test: v => /^[a-z0-9._%+-]+@usek\.edu\.lb$/.test(v.toLowerCase()), msg: "Use your university e-mail (…@usek.edu.lb)." },
  phone: { test: v => !v || /^\+961 ?\d{1,2} ?\d{3} ?\d{3}$/.test(v), msg: "Phone must be a Lebanese number, e.g. +961 3 123 456." },
  gpa: { test: v => v !== "" && Number(v) >= 40 && Number(v) <= 100, msg: "GPA must be a number between 40 and 100." },
  team_size: { test: v => /^[+-]?\d+$/.test(v) && Number(v) >= 1 && Number(v) <= 4, msg: "Team size must be 1, 2, 3 or 4." },
};

const form = document.querySelector("form.profile");

function showError(input, message) {
  const label = input.closest("label");
  let span = label.querySelector(".error");
  if (!span) { span = document.createElement("span"); span.className = "error"; label.append(span); }
  span.textContent = message;
  label.classList.toggle("invalid", message !== "");
  if (message === "") span.remove();
}

form.noValidate = true;   // this script replaces the browser bubbles with the SAME messages as the server
const serverOnly = new URLSearchParams(location.search).has("nocheck");   // ?nocheck=1 tests the server alone

form.addEventListener("submit", (event) => {
  if (serverOnly) return;
  let firstBad = null;
  for (const [name, rule] of Object.entries(RULES)) {
    const input = form.elements[name];
    const ok = rule.test(input.value.trim());
    showError(input, ok ? "" : (!input.value.trim() && input.required ? "This field is required." : rule.msg));
    if (!ok && !firstBad) firstBad = input;
  }
  if (firstBad) { event.preventDefault(); firstBad.focus(); }   // stay on the page
});
