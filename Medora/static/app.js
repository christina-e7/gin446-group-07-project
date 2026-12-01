/*
MEDORA JAVASCRIPT — presentation walkthrough
This file controls the interactive parts of the website. Flask/Python still
handles the real data, authentication, validation and permission checks.

Useful JavaScript vocabulary:
- document.querySelector('#id') = find one HTML element by its id.
- document.querySelectorAll('.class') = find all matching elements.
- addEventListener('submit', ...) = run code when an event occurs.
- async / await = wait for a server request without freezing the page.
- fetch('/api/...') = send a request to a Flask route.
- response.json() = convert the JSON response to a JavaScript value.
- textContent = display text safely inside an HTML element.
*/

// 1. The base HTML template puts the CSRF token in a <meta> tag.
//    We send that token in POST requests to protect against forged requests.
//    ?. means "only read the property if the element exists" (no crash).
//    The dashboard template stores the logged-in person's role in #role.
//    On the public home/login pages there is no #role, so role is undefined.
const csrf = document.querySelector('meta[name=csrf]')?.content;
const role = document.querySelector('#role')?.dataset.role;
/*
2. APPOINTMENT STATUS RULES (for the interface only)
Each role has a list of allowed NEXT statuses for each CURRENT status.
Example: an assistant can move a Booked appointment to Confirmed or Cancelled.
The expression actions[role][appointment.status] finds that list.
IMPORTANT: Hiding buttons is NOT security. Python checks permission again.
*/
const actions = {
  patient: {Booked:['Cancelled'],Confirmed:['Cancelled']},
  assistant: {Booked:['Confirmed','Cancelled'],Confirmed:['Waiting','Cancelled']},
  doctor: {Waiting:['In consultation'],'In consultation':['Completed']},
  admin: {Booked:['Confirmed','Cancelled'],Confirmed:['Waiting','Cancelled'],Waiting:['In consultation'],'In consultation':['Completed']}
};
/*
3. DATA AND DATE HELPERS
appointments starts as an empty array; refresh() fills it with server data.
active is the list of unfinished statuses used by the dashboard counters.
now() produces a local date/time such as "2026-12-01T16:30".
readable() changes the T to a separator for nicer display in the table.
*/
let appointments = [];
const active = ['Booked','Confirmed','Waiting','In consultation'];
const now = () => new Date().toLocaleString('sv-SE').replace(' ','T').slice(0,16);
const readable = date => date.replace('T',' · ');

/*
4. fillSlots(slots): SHOW AVAILABLE DOCTOR TIMES
Parameter "slots" is an array received from Flask, for example:
[{id: 3, name: "Dr. Sarah Haddad", start: "2026-12-02T10:00"}]
- Find the <select id="slots"> element.
- Remove old options using replaceChildren().
- Create one <option> per available appointment using new Option(label, value).
- Scroll to the booking form so the user can choose a time.
This function updates the page only; it does not create an appointment.
*/
function fillSlots(slots) {
  const select = document.querySelector('#slots');
  // Reset the menu; the first option is a placeholder, not a valid slot.
  select.replaceChildren(new Option(slots.length ? 'Choose a time' : 'No available slots', ''));
  for (const slot of slots) {
    select.add(new Option(slot.name + ' · ' + readable(slot.start), slot.id));
  }
  document.querySelector('#booking').scrollIntoView({behavior:'smooth',block:'center'});
}
/*
5. WHEN A DOCTOR'S "EXPLORE AVAILABILITY" BUTTON IS CLICKED
querySelectorAll('.choose') finds every doctor button.
forEach attaches one click handler to each button.
async allows await inside that handler; button.dataset.doctor comes from
the button's HTML data-doctor attribute.
- Disable the button while loading to avoid repeated clicks.
- GET /api/slots?doctor=... asks Flask for that doctor's free times.
- response.ok means the HTTP request succeeded (2xx).
- await response.json() reads the returned JSON array.
- try handles success; catch shows an error; finally enables the button.
*/
document.querySelectorAll('.choose').forEach(button => button.onclick = async () => {
  button.disabled=true;
  document.querySelector('#selected-doctor').textContent='Loading available times…';
  try {
    // GET sends the doctor ID in the URL query string.
    const response = await fetch('/api/slots?doctor=' + button.dataset.doctor);
    if (!response.ok) throw Error('Unable to load availability.');
    document.querySelector('#selected-doctor').textContent = 'Dr. ' + button.dataset.name;
    fillSlots(await response.json());
  } catch (error) { fillSlots([]); document.querySelector('#selected-doctor').textContent = error.message; }
  finally { button.disabled=false; }
});
/*
6. SMART BOOKING FORM
The #smart form is present only for roles allowed to book appointments.
The submit event fires when the user presses its submit button.
event.preventDefault() prevents a full page reload so results appear here.
fetch('/api/smart', ...) sends the typed request in a POST request:
- Content-Type announces that the body is JSON.
- X-CSRF-Token protects this request.
- JSON.stringify turns {text: ...} into JSON text for Flask.
The Flask endpoint is responsible for matching times (including Gemini).
JavaScript only shows the returned matches and lets users select one.
*/
document.querySelector('#smart')?.addEventListener('submit', async event => {
  event.preventDefault(); // Stay on this page while we request matches.
  const output = document.querySelector('#smart-result');
  const button=event.currentTarget.querySelector('button[type=submit]');
  button.disabled=true;
  output.textContent = 'Finding available times…';
  try {
    // POST sends the user's prompt to the Flask smart-booking API.
    const response = await fetch('/api/smart', {
      method:'POST', headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
      body:JSON.stringify({text:document.querySelector('#prompt').value})
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error);
    output.textContent = data.matches.length + ' matching times. Choose one below.';
    fillSlots(data.matches);
  } catch (error) { output.textContent = error.message; }
  finally { button.disabled=false; }
});

/*
7. hidden(form, name, value): ADD AN INVISIBLE FORM FIELD
Some forms are created directly with JavaScript instead of being written
in HTML. A hidden input sends extra values when that form is submitted.
Here it sends the CSRF token and the requested appointment status.
The browser does NOT display hidden inputs, but Flask receives their values.
*/
function hidden(form, name, value) {
  const input = document.createElement('input');
  input.type='hidden';input.name=name;input.value=value;form.append(input);
}
/*
8. statusButton(appointment, next): BUILD ONE STATUS-CHANGE BUTTON
For example, "Confirmed" or "Cancelled".
We create a form so the server receives a normal POST submission to
/appointment/<id>/status rather than updating data only in the browser.
If the next status is Cancelled, confirm() asks the user to approve.
Returning the form lets renderAppointments() insert it into the table.
*/
function statusButton(a, next) {
  // Create an HTML form in memory; it will be appended to the table.
  const form=document.createElement('form');
  form.method='post';form.action='/appointment/'+a.id+'/status';
  hidden(form,'csrf',csrf);hidden(form,'status',next);
  const button=document.createElement('button');
  button.textContent=next;button.className='secondary small-button';
  if (next==='Cancelled') button.onclick=e => {
    if (!confirm('Cancel this appointment?')) e.preventDefault();
  };
  form.append(button);
  return form;
}
/*
9. renderAppointments(): DRAW THE TABLE
- Find <tbody id="appointments">.
- Clear previous rows so refreshing does not duplicate appointments.
- If empty, display "No appointments yet."
- Otherwise, create a row for each appointment and four text cells:
  date/time, doctor, patient and current status.
- Add status-change buttons allowed for this role; otherwise show a dash.
The variable "a" means one appointment from the appointments array.
textContent displays values as TEXT (not executable HTML), which is safer.
*/
function renderAppointments() {
  const tbody=document.querySelector('#appointments');
  tbody.replaceChildren();
  if (!appointments.length) {
    const tr=tbody.insertRow();const td=tr.insertCell();td.colSpan=5;
    td.textContent='No appointments yet.';return;
  }
  for (const a of appointments) {
    // Each appointment becomes one <tr> (table row).
    const tr=tbody.insertRow();
    for (const value of [readable(a.start),a.doctor,a.patient,a.status]) {
      const td=tr.insertCell();td.textContent=value;
      if(value===a.status) td.className='status status-'+a.status.toLowerCase().replaceAll(' ','-');
    }
    const cell=tr.insertCell();cell.className='action-cell';
    for (const next of actions[role][a.status] || []) cell.append(statusButton(a,next));
    if (!cell.children.length) cell.textContent='—';
  }
}
/*
10. updateStats(): CALCULATE THE THREE DASHBOARD NUMBERS
filter(...) makes a new array of records satisfying a condition.
includes(...) checks whether a status appears in the active list.
The counters depend on role:
PATIENT: upcoming active visits, completed, cancelled.
DOCTOR: today's active visits, waiting, completed.
ASSISTANT/ADMIN: all active visits, waiting, completed.
data-stat attributes identify the three numbers to update on screen.
*/
function updateStats() {
  const ongoing=appointments.filter(a=>active.includes(a.status));
  let numbers;
  if (role==='patient') numbers=[
    ongoing.filter(a=>a.start>=now()).length,
    appointments.filter(a=>a.status==='Completed').length,
    appointments.filter(a=>a.status==='Cancelled').length
  ];
  else if (role==='doctor') numbers=[
    ongoing.filter(a=>a.start.startsWith(now().slice(0,10))).length,
    appointments.filter(a=>a.status==='Waiting').length,
    appointments.filter(a=>a.status==='Completed').length
  ];
  else numbers=[
    ongoing.length,
    appointments.filter(a=>a.status==='Waiting').length,
    appointments.filter(a=>a.status==='Completed').length
  ];
  // Update the three cards in the same order as the HTML data-stat elements.
  document.querySelectorAll('[data-stat]').forEach((el,i)=>el.textContent=numbers[i]);
}
/*
11. refresh(): GET FRESH APPOINTMENTS FROM FLASK
GET /api/appointments returns the records that this user is authorized
to view. If the server responds with an error, we show a message instead.
await response.json() converts the JSON list into the appointments array.
Then we redraw the rows and recalculate the three counters.
We never use JavaScript to grant access to private patient information.
*/
async function refresh() {
  try {
    const response=await fetch('/api/appointments');
    if (!response.ok) throw Error();
    // Convert server JSON into records, then update the screen.
    appointments=await response.json();
    renderAppointments();
    updateStats();
    document.querySelector('#refresh-status').textContent='Updated just now · Auto-refresh every 8 seconds';
  } catch(error) {document.querySelector('#refresh-status').textContent='Could not refresh. Please try again.';}
}
/*
12. AUTOMATIC REFRESH
Only signed-in dashboard pages contain #role.
refresh() loads data now; setInterval(refresh, 8000) repeats it every
8,000 milliseconds = 8 seconds. The Refresh button also calls it manually.
There is no interval on public pages because role is undefined.
*/
if (role) {
  refresh();
  setInterval(refresh,8000);
  document.querySelector('#refresh').onclick=refresh;
}

/*
13. SHOW / HIDE PASSWORD
data-password="password" points to the password input with id="password".
Clicking Show changes the input type from password to text; clicking Hide
changes it back. aria-pressed tells accessibility tools its current state.
This is a display-only feature: the value and login logic stay unchanged.
*/
document.querySelectorAll('[data-password]').forEach(button => {
  button.addEventListener('click', () => {
    const input = document.getElementById(button.dataset.password);
    const showing = input.type === 'password';
    input.type = showing ? 'text' : 'password';
    button.textContent = showing ? 'Hide' : 'Show';
    button.setAttribute('aria-pressed', String(showing));
  });
});
