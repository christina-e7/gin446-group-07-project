# Imports: database, dates, security, Flask web tools and HTTP requests to Gemini.
import os, secrets, sqlite3, datetime as dt, functools, json, urllib.request
from flask import Flask, render_template, request, redirect, url_for, session, g, abort, jsonify, flash
from werkzeug.security import generate_password_hash, check_password_hash
# App setup: creates Flask and configures the database, session cookies and request size.
app=Flask(__name__)
app.config.update(SECRET_KEY=os.environ.get('SECRET_KEY') or secrets.token_hex(32), DATABASE=os.environ.get('DATABASE_PATH','medora.db'), MAX_CONTENT_LENGTH=1024*1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE')=='1')
# Database connection: reuse one SQLite connection per request and enforce foreign keys.
def db():
    if 'db' not in g:
        g.db=sqlite3.connect(app.config['DATABASE']); g.db.row_factory=sqlite3.Row; g.db.execute('PRAGMA foreign_keys=ON')
    return g.db
# Close the database automatically when Flask finishes the request.
@app.teardown_appcontext
def close(e):
    if 'db' in g: g.db.close()
# Database setup: create users, doctor time slots and appointments if they do not exist.
def init():
    # The unique index allows only one non-cancelled booking per slot, even with concurrent requests.
    d=db(); d.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('patient','doctor','assistant','admin')),specialty TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS slots(id INTEGER PRIMARY KEY,doctor INTEGER REFERENCES users(id),start TEXT NOT NULL,UNIQUE(doctor,start));
    CREATE TABLE IF NOT EXISTS appointments(id INTEGER PRIMARY KEY,slot INTEGER REFERENCES slots(id),patient INTEGER REFERENCES users(id),status TEXT NOT NULL DEFAULT 'Booked',created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE UNIQUE INDEX IF NOT EXISTS one_booking ON appointments(slot) WHERE status!='Cancelled';'''); d.commit()
    # Demo mode: create fictional accounts and available times only when explicitly enabled.
    if os.environ.get('DEMO_MODE','0')=='1':
        # Update the legacy cardiologist email without creating a duplicate account.
        d.execute(
            "UPDATE users SET email=? WHERE email=? "
            "AND role='doctor' AND specialty='Cardiology' "
            "AND NOT EXISTS (SELECT 1 FROM users WHERE email=?)",
            ('cardio@medora.test', 'doctor@medora.test', 'cardio@medora.test')
        )

        # Seed six demo accounts; hash the password and keep existing accounts unchanged.
        for name,email,role,specialty in [('Sarah Haddad','cardio@medora.test','doctor','Cardiology'),('Adam Khoury','eye@medora.test','doctor','Ophthalmology'),('Lina Saad','general@medora.test','doctor','General Medicine'),('Reception','assistant@medora.test','assistant',''),('Clinic Admin','admin@medora.test','admin',''),('Demo Patient','patient@medora.test','patient','')]:
            if not d.execute('SELECT 1 FROM users WHERE email=?',(email,)).fetchone(): d.execute('INSERT INTO users(name,email,password,role,specialty) VALUES(?,?,?,?,?)',(name,email,generate_password_hash(os.environ['DEMO_PASSWORD']),role,specialty))
        # Add five example times per day for each doctor over the next seven calendar days.
        for u in d.execute("SELECT id FROM users WHERE role='doctor'").fetchall():
            for day in range(7):
                date=dt.date.today()+dt.timedelta(days=day)
                for hour in (9,10,11,14,15):
                    d.execute('INSERT OR IGNORE INTO slots(doctor,start) VALUES(?,?)',(u['id'],f'{date}T{hour:02}:00'))
        d.commit()
# Before every request: load the logged-in user and check the CSRF token on POST requests.
@app.before_request
def before():
    g.user=db().execute('SELECT id,name,email,password,role,specialty FROM users WHERE id=?',(session.get('uid'),)).fetchone()
    if 'csrf' not in session: session['csrf']=secrets.token_hex(24)
    if request.method=='POST' and not secrets.compare_digest(session['csrf'],request.form.get('csrf','') or request.headers.get('X-CSRF-Token','')): abort(400)
# Authorization: redirect guests to login and reject users whose role is not allowed.
def roles(*allowed):
    def deco(fn):
        @functools.wraps(fn)
        def wrapped(*a,**k):
            if not g.user: return redirect(url_for('login'))
            if g.user['role'] not in allowed: abort(403)
            return fn(*a,**k)
        return wrapped
    return deco
# Home page: send signed-in users to their dashboard; show the public home page otherwise.
@app.route('/')
def home(): return redirect(url_for('dashboard')) if g.user else render_template('home.html')
# Login: GET displays the form; POST checks the email and password hash, then saves the user ID in the session.
@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        # Parameterized SQL keeps the submitted email separate from the SQL command.
        u=db().execute('SELECT * FROM users WHERE email=?',(request.form.get('email','').strip().lower(),)).fetchone()
        if u and check_password_hash(u['password'],request.form.get('password','')):
            session.clear(); session['uid']=u['id']; return redirect(url_for('dashboard'))
        flash('Invalid email or password.')
    return render_template('login.html',register=False)
# Registration: validate details, hash the password, create a patient account and sign them in.
@app.route('/register',methods=['GET','POST'])
def register():
    if request.method=='POST':
        name=request.form.get('name','').strip(); email=request.form.get('email','').strip().lower(); pw=request.form.get('password','')
        # Server-side validation: require a name, a basic email format and a 10-128 character password.
        if not name or len(name)>100 or '@' not in email or len(email)>200 or not 10<=len(pw)<=128: flash('Enter a valid name, email and password (10–128 characters).')
        else:
            try:
                cur=db().execute('INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)',(name,email,generate_password_hash(pw),'patient')); db().commit(); session.clear(); session['uid']=cur.lastrowid; return redirect(url_for('dashboard'))
            except sqlite3.IntegrityError: flash('Email already registered.')
    return render_template('login.html',register=True)
# Logout: clear the session and return to the public home page.
@app.post('/logout')
def logout(): session.clear(); return redirect(url_for('home'))
# Appointment list: join appointments, slots and users to get patient and doctor names, time and status.
def appointments():
    sql='SELECT a.id,a.status,s.start,d.name doctor,p.name patient, s.doctor doctor_id FROM appointments a JOIN slots s ON s.id=a.slot JOIN users d ON d.id=s.doctor JOIN users p ON p.id=a.patient'; role=g.user['role']; args=[]
    # Patients see only their own bookings; doctors see only their own schedule; staff see clinic-wide records.
    if role=='patient': sql+=' WHERE a.patient=?'; args=[g.user['id']]
    if role=='doctor': sql+=' WHERE s.doctor=?'; args=[g.user['id']]
    return [dict(r) for r in db().execute(sql+' ORDER BY s.start',args)]

# Dashboard statistics: calculate role-specific counts without treating cancelled or completed visits as active.
def counts(rows, role):
    active=[a for a in rows if a['status'] not in ('Cancelled','Completed')]
    if role=='patient':
        return [('Upcoming',len([a for a in active if a['start']>=dt.datetime.now().isoformat(timespec='minutes')])),('Completed',len([a for a in rows if a['status']=='Completed'])),('Cancelled',len([a for a in rows if a['status']=='Cancelled']))]
    if role=='doctor':
        today=dt.date.today().isoformat()
        return [("Today's visits",len([a for a in active if a['start'].startswith(today)])),('Waiting',len([a for a in rows if a['status']=='Waiting'])),('Completed',len([a for a in rows if a['status']=='Completed']))]
    return [('Active appointments',len(active)),('Waiting room',len([a for a in rows if a['status']=='Waiting'])),('Completed',len([a for a in rows if a['status']=='Completed']))]

# Dashboard: load doctors, permitted patient/staff lists and counters, then render the shared HTML template.
@app.get('/dashboard')
@roles('patient','doctor','assistant','admin')
def dashboard():
    doctors=db().execute("SELECT id,name,specialty FROM users WHERE role='doctor'").fetchall(); patients=db().execute("SELECT id,name FROM users WHERE role='patient'").fetchall() if g.user['role'] in ('assistant','admin') else []
    staff=db().execute('SELECT id,name,email,role,specialty FROM users ORDER BY role').fetchall() if g.user['role']=='admin' else []
    rows=appointments(); return render_template('dashboard.html',doctors=doctors,patients=patients,staff=staff,rows=rows,stats=counts(rows,g.user['role']))
# Appointment API: return the authorized appointment list as JSON for JavaScript auto-refresh.
@app.get('/api/appointments')
@roles('patient','doctor','assistant','admin')
def api_appointments(): return jsonify(appointments())
# Available slots API: return the selected doctor's future times that have no non-cancelled booking.
@app.get('/api/slots')
@roles('patient','assistant','admin')
def slots():
    return jsonify([dict(r) for r in db().execute("SELECT s.id,s.start,u.name,u.specialty FROM slots s JOIN users u ON u.id=s.doctor WHERE s.doctor=? AND s.start>=? AND NOT EXISTS(SELECT 1 FROM appointments a WHERE a.slot=s.id AND a.status!='Cancelled') ORDER BY s.start",(request.args.get('doctor',type=int),dt.datetime.now().isoformat(timespec='minutes')))])
# Booking: select the patient, validate the slot and save an appointment in SQLite.
@app.post('/book')
@roles('patient','assistant','admin')
def book():
    slot=request.form.get('slot',type=int); patient=g.user['id'] if g.user['role']=='patient' else request.form.get('patient',type=int)
    # The server checks the patient and future slot rather than trusting the browser.
    if not db().execute("SELECT 1 FROM users WHERE id=? AND role='patient'",(patient,)).fetchone() or not db().execute('SELECT 1 FROM slots WHERE id=? AND start>=?',(slot,dt.datetime.now().isoformat(timespec='minutes'))).fetchone(): abort(400)
    # The database unique index rejects double booking; show a friendly message if a slot is taken.
    try: db().execute('INSERT INTO appointments(slot,patient) VALUES(?,?)',(slot,patient)); db().commit(); flash('Appointment booked.')
    except sqlite3.IntegrityError: flash('That slot is already booked. Choose another.')
    return redirect(url_for('dashboard'))

# Appointment status: handle cancellation, confirmation, arrival and consultation progress.
@app.post('/appointment/<int:id>/status')
@roles('patient','doctor','assistant','admin')
def status(id):
    a=db().execute('SELECT a.*,s.doctor FROM appointments a JOIN slots s ON s.id=a.slot WHERE a.id=?',(id,)).fetchone(); role=g.user['role']; new=request.form.get('status')
    if not a: abort(404)
    # Ownership check: patients and doctors cannot change somebody else's appointment.
    if role=='patient' and a['patient']!=g.user['id'] or role=='doctor' and a['doctor']!=g.user['id']: abort(403)
    # Valid status transitions depend on the role and current appointment status.
    allowed={'patient':{'Booked':['Cancelled'],'Confirmed':['Cancelled']},'assistant':{'Booked':['Confirmed','Cancelled'],'Confirmed':['Waiting','Cancelled']},'doctor':{'Waiting':['In consultation'],'In consultation':['Completed']},'admin':{'Booked':['Confirmed','Cancelled'],'Confirmed':['Waiting','Cancelled'],'Waiting':['In consultation'],'In consultation':['Completed']}}
    if new not in allowed[role].get(a['status'],[]): abort(400)
    db().execute('UPDATE appointments SET status=? WHERE id=? AND status=?',(new,id,a['status'])); db().commit(); return redirect(url_for('dashboard'))
# Doctor availability: add a future slot on a half-hour boundary and ignore duplicate times.
@app.post('/availability')
@roles('doctor','assistant','admin')
def availability():
    doctor=g.user['id'] if g.user['role']=='doctor' else request.form.get('doctor',type=int)
    try: start=dt.datetime.fromisoformat(request.form['start']); assert start>dt.datetime.now() and start.minute in (0,30) and start.second==0
    except (ValueError,KeyError,AssertionError,TypeError): abort(400)
    if not db().execute("SELECT 1 FROM users WHERE id=? AND role='doctor'",(doctor,)).fetchone(): abort(400)
    db().execute('INSERT OR IGNORE INTO slots(doctor,start) VALUES(?,?)',(doctor,start.isoformat(timespec='minutes'))); db().commit(); flash('Availability saved.'); return redirect(url_for('dashboard'))
# Admin-only staff creation: validate details and save a hashed password for a doctor or assistant.
@app.post('/staff')
@roles('admin')
def staff():
    role=request.form.get('role'); name=request.form.get('name','').strip(); email=request.form.get('email','').strip().lower(); pw=request.form.get('password',''); specialty=request.form.get('specialty','').strip()
    if role not in ('doctor','assistant') or not name or '@' not in email or not 10<=len(pw)<=128 or (role=='doctor' and not specialty): abort(400)
    try: db().execute('INSERT INTO users(name,email,password,role,specialty) VALUES(?,?,?,?,?)',(name,email,generate_password_hash(pw),role,specialty)); db().commit(); flash('Staff account created.')
    except sqlite3.IntegrityError: flash('Email already exists.')
    return redirect(url_for('dashboard'))
# Gemini smart booking: interpret a scheduling request, then find actual available slots in SQLite.
@app.post('/api/smart')
@roles('patient','assistant','admin')
def smart():
    # Read the API key from the server environment, never from browser JavaScript.
    key=os.environ.get('GEMINI_API_KEY'); text=(request.get_json(silent=True) or {}).get('text','')
    if not isinstance(text,str) or not 1<=len(text)<=500: return jsonify(error='Enter a scheduling request (up to 500 characters).'),400
    if not key: return jsonify(error='Gemini is not configured. Use manual booking.'),503
    # Give Gemini only the scheduling task and the specialties available in this clinic.
    specialties=[r[0] for r in db().execute("SELECT DISTINCT specialty FROM users WHERE role='doctor'")]
    prompt=f'Extract only explicitly requested appointment scheduling preferences, never diagnose or infer a specialty from symptoms. Today is {dt.date.today()}. Allowed specialties: {specialties}. Return JSON with specialty (or null), date (YYYY-MM-DD or null), period (morning, afternoon or null). Request: {text}'
    try:
        # Send the prompt to Gemini over HTTPS and decode its structured JSON response.
        req=urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models/'+os.environ.get('GEMINI_MODEL','gemini-2.5-flash')+':generateContent',data=json.dumps({'contents':[{'parts':[{'text':prompt}]}],'generationConfig':{'responseMimeType':'application/json'}}).encode(),headers={'Content-Type':'application/json','x-goog-api-key':key}); result=json.loads(urllib.request.urlopen(req,timeout=15).read()); prefs=json.loads(result['candidates'][0]['content']['parts'][0]['text']); spec=prefs.get('specialty'); date=prefs.get('date'); period=prefs.get('period')
        # Validate the returned specialty, date and time period before using them.
        if spec is not None and spec not in specialties or period not in (None,'morning','afternoon'): raise ValueError()
        if date is not None: dt.date.fromisoformat(date)
        # Search real free slots, filter by preferences and return at most ten matches. No booking is made here.
        matches=[dict(r) for r in db().execute("SELECT s.id,s.start,u.name,u.specialty FROM slots s JOIN users u ON u.id=s.doctor WHERE s.start>=? AND NOT EXISTS(SELECT 1 FROM appointments a WHERE a.slot=s.id AND a.status!='Cancelled') ORDER BY s.start",(dt.datetime.now().isoformat(timespec='minutes'),)) if (not spec or r['specialty']==spec) and (not date or r['start'].startswith(date)) and (not period or (int(r['start'][11:13])<12)==(period=='morning'))][:10]; return jsonify(matches=matches)
    except Exception: return jsonify(error='AI service unavailable or returned invalid data. Use manual booking.'),502
# Initialize the database on startup; run the local Flask server when this file is executed directly.
with app.app_context(): init()
if __name__=='__main__': app.run(port=5000)
