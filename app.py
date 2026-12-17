import os, io, hmac, hashlib
from datetime import date, datetime, timedelta
from functools import wraps
from decimal import Decimal
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file, jsonify, abort
import mysql.connector
from mysql.connector import Error
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

try:
    import razorpay
except ImportError:
    razorpay = None

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv('SECRET_KEY')

if not app.secret_key:
    raise RuntimeError("SECRET_KEY is missing from environment variables")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.getenv('SESSION_COOKIE_SECURE','0') == '1'
)

DB_CONFIG = {
    'host': os.getenv('MYSQL_HOST', 'localhost'),
    'user': os.getenv('MYSQL_USER', 'root'),
    'password': os.getenv('MYSQL_PASSWORD', ''),
    'database': os.getenv('MYSQL_DATABASE', 'hotel_booking_db')
}

RAZORPAY_KEY_ID = os.getenv('RAZORPAY_KEY_ID', '')
RAZORPAY_KEY_SECRET = os.getenv('RAZORPAY_KEY_SECRET', '')
TAX_RATE = Decimal(os.getenv('TAX_RATE', '5.00'))
ADVANCE_RATE = Decimal('50.00')
CANCELLATION_RATE = Decimal('10.00')


def db():
    return mysql.connector.connect(**DB_CONFIG)


def query(sql, params=(), one=False, commit=False):
    conn = db(); cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        if commit:
            conn.commit(); return cur.lastrowid
        rows = cur.fetchall()
        return rows[0] if one and rows else (None if one else rows)
    finally:
        cur.close(); conn.close()


def execute(sql, params=()):
    conn = db(); cur = conn.cursor()
    try:
        cur.execute(sql, params); conn.commit(); return cur.lastrowid
    finally:
        cur.close(); conn.close()


def money(value):
    return Decimal(str(value or 0)).quantize(Decimal('0.01'))

def pricing(subtotal, discount=Decimal('0')):
    taxable = money(subtotal) - money(discount)
    tax = (taxable * TAX_RATE / Decimal('100')).quantize(Decimal('0.01'))
    total = taxable + tax
    advance = (total * ADVANCE_RATE / Decimal('100')).quantize(Decimal('0.01'))
    balance = total - advance
    return money(taxable), tax, money(total), money(advance), money(balance)

def add_notification(user_id, title, message, booking_id=None, kind='booking'):
    execute('INSERT INTO notifications(user_id,booking_id,type,title,message) VALUES(%s,%s,%s,%s,%s)',
            (user_id, booking_id, kind, title, message))

@app.context_processor
def security_globals():
    if 'csrf_token' not in session:
        session['csrf_token'] = hmac.new(app.secret_key.encode(), os.urandom(32), hashlib.sha256).hexdigest()
    return {'csrf_token': session['csrf_token'], 'tax_rate': TAX_RATE, 'advance_rate': ADVANCE_RATE, 'cancellation_rate': CANCELLATION_RATE}

@app.before_request
def csrf_protect():
    if request.method == 'POST' and request.endpoint not in ('verify_payment',):
        token = request.form.get('csrf_token') or request.headers.get('X-CSRF-Token')
        if not token or not hmac.compare_digest(token, session.get('csrf_token','')):
            abort(400, description='Invalid security token. Please refresh the page and try again.')


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login first.', 'warning'); return redirect(url_for('login', next=request.path))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if session.get('role') != 'admin':
            flash('Admin access required.', 'danger'); return redirect(url_for('login'))
        return fn(*args, **kwargs)
    return wrapper


def nights_between(checkin, checkout):
    return (checkout - checkin).days


def available_rooms(room_type_id, checkin, checkout, exclude_booking=None):
    sql = '''SELECT r.* FROM rooms r WHERE r.room_type_id=%s AND r.status='Available'
             AND r.id NOT IN (SELECT b.room_id FROM bookings b
             WHERE b.status NOT IN ('Cancelled','Rejected')
             AND b.check_in < %s AND b.check_out > %s'''
    params = [room_type_id, checkout, checkin]
    if exclude_booking:
        sql += ' AND b.id <> %s'; params.append(exclude_booking)
    sql += ') ORDER BY r.room_number'
    return query(sql, params)


@app.context_processor
def globals_processor():
    return {'hotel': query('SELECT * FROM hotel_info WHERE id=1', one=True) or {}}


@app.route('/')
def home():
    rooms = query('SELECT * FROM room_types WHERE active=1 ORDER BY featured DESC, price ASC LIMIT 4')
    offers = query('SELECT * FROM offers WHERE active=1 AND start_date<=CURDATE() AND end_date>=CURDATE() ORDER BY discount_percent DESC')
    reviews = query('''SELECT rv.*, u.name FROM reviews rv JOIN users u ON u.id=rv.user_id
                       WHERE rv.visible=1 ORDER BY rv.created_at DESC LIMIT 6''')
    facilities = query('SELECT * FROM facilities WHERE active=1 ORDER BY sort_order')
    gallery = query('SELECT * FROM gallery_images WHERE active=1 ORDER BY featured DESC, id DESC LIMIT 8')
    return render_template('home.html', rooms=rooms, offers=offers, reviews=reviews, facilities=facilities, gallery=gallery)


@app.route('/rooms')
def rooms():
    types = query('SELECT * FROM room_types WHERE active=1 ORDER BY price')
    ci = request.args.get('check_in'); co = request.args.get('check_out'); guests = int(request.args.get('guests', 1))
    available_ids = None
    if ci and co:
        try:
            d1=datetime.strptime(ci,'%Y-%m-%d').date(); d2=datetime.strptime(co,'%Y-%m-%d').date()
            available_ids={r['room_type_id'] for r in query('''SELECT DISTINCT r.room_type_id FROM rooms r
                WHERE r.status='Available' AND r.id NOT IN (SELECT b.room_id FROM bookings b WHERE b.status NOT IN ('Cancelled','Rejected') AND b.check_in < %s AND b.check_out > %s)''',(d2,d1))}
        except ValueError: pass
    for t in types:
        t['available'] = available_ids is None or t['id'] in available_ids
    return render_template('rooms.html', rooms=types, check_in=ci, check_out=co, guests=guests)


@app.route('/room/<int:room_type_id>')
def room_detail(room_type_id):
    room = query('SELECT * FROM room_types WHERE id=%s AND active=1', (room_type_id,), one=True)
    if not room: return redirect(url_for('rooms'))
    images=query('SELECT * FROM room_images WHERE room_type_id=%s ORDER BY sort_order',(room_type_id,))
    amenities=query('SELECT * FROM amenities WHERE room_type_id=%s ORDER BY name',(room_type_id,))
    return render_template('room_detail.html', room=room, images=images, amenities=amenities)


@app.route('/gallery')
def gallery():
    categories=['Hotel','Exterior','Reception','Lobby','Restaurant','Swimming Pool','Gym','Parking','Deluxe','Premium','Family','Suite']
    selected=request.args.get('category','All')
    if selected == 'All': imgs=query('SELECT * FROM gallery_images WHERE active=1 ORDER BY category, featured DESC, id DESC')
    else: imgs=query('SELECT * FROM gallery_images WHERE active=1 AND category=%s ORDER BY featured DESC,id DESC',(selected,))
    return render_template('gallery.html', images=imgs, categories=categories, selected=selected)


@app.route('/offers')
def offers():
    return render_template('offers.html', offers=query('SELECT * FROM offers WHERE active=1 ORDER BY end_date'))


@app.route('/about')
def about():
    return render_template('about.html', facilities=query('SELECT * FROM facilities WHERE active=1 ORDER BY sort_order'))


@app.route('/contact')
def contact():
    return render_template('contact.html')


@app.route('/search')
def search():
    ci=request.args.get('check_in'); co=request.args.get('check_out'); guests=int(request.args.get('guests',1))
    if not ci or not co: return redirect(url_for('rooms'))
    try:
        d1=datetime.strptime(ci,'%Y-%m-%d').date(); d2=datetime.strptime(co,'%Y-%m-%d').date()
        if d2<=d1: raise ValueError
    except ValueError:
        flash('Please enter valid check-in and check-out dates.','danger'); return redirect(url_for('home'))
    rows=query('''SELECT rt.*, COUNT(DISTINCT r.id) AS total_rooms,
        SUM(CASE WHEN r.id NOT IN (SELECT b.room_id FROM bookings b WHERE b.status NOT IN ('Cancelled','Rejected') AND b.check_in < %s AND b.check_out > %s) THEN 1 ELSE 0 END) AS available_rooms
        FROM room_types rt LEFT JOIN rooms r ON r.room_type_id=rt.id AND r.status='Available'
        WHERE rt.active=1 AND rt.capacity >= %s GROUP BY rt.id ORDER BY rt.price''',(d2,d1,guests))
    return render_template('search.html', rooms=rows, check_in=ci, check_out=co, guests=guests)


@app.route('/register', methods=['GET','POST'])
def register():
    if request.method=='POST':
        name=request.form['name'].strip(); email=request.form['email'].strip().lower(); phone=request.form['phone'].strip(); pw=request.form['password']
        if query('SELECT id FROM users WHERE email=%s',(email,),one=True): flash('Email already registered.','danger'); return redirect(url_for('register'))
        execute('INSERT INTO users(name,email,phone,password_hash,role) VALUES(%s,%s,%s,%s,"customer")',(name,email,phone,generate_password_hash(pw)))
        flash('Registration successful. Please login.','success'); return redirect(url_for('login'))
    return render_template('register.html')


@app.route('/login', methods=['GET','POST'])
def login():
    if request.method=='POST':
        user=query('SELECT * FROM users WHERE email=%s',(request.form['email'].strip().lower(),),one=True)
        if user and check_password_hash(user['password_hash'],request.form['password']):
            session['user_id']=user['id']; session['role']=user['role']; session['name']=user['name']
            return redirect(request.args.get('next') or (url_for('admin_dashboard') if user['role']=='admin' else url_for('home')))
        flash('Invalid email or password.','danger')
    return render_template('login.html')


@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('home'))


@app.route('/profile', methods=['GET','POST'])
@login_required
def profile():
    if request.method=='POST':
        execute('UPDATE users SET name=%s, phone=%s WHERE id=%s',(request.form['name'],request.form['phone'],session['user_id']))
        session['name']=request.form['name']; flash('Profile updated.','success')
    return render_template('profile.html', user=query('SELECT * FROM users WHERE id=%s',(session['user_id'],),one=True))


@app.route('/book/<int:room_type_id>', methods=['GET','POST'])
@login_required
def booking(room_type_id):
    room=query('SELECT * FROM room_types WHERE id=%s AND active=1',(room_type_id,),one=True)
    if not room: return redirect(url_for('rooms'))
    if request.method=='POST':
        try:
            ci=datetime.strptime(request.form['check_in'],'%Y-%m-%d').date()
            co=datetime.strptime(request.form['check_out'],'%Y-%m-%d').date()
            guests=int(request.form['guests'])
            if co<=ci or guests<1 or guests>room['capacity'] or ci < date.today():
                raise ValueError
            available=available_rooms(room_type_id,ci,co)
            if not available:
                flash('This room type is not available for those dates. Please choose different dates.','danger')
                return redirect(request.url)

            nights=nights_between(ci,co)
            subtotal=money(Decimal(str(room['price']))*nights)
            discount=Decimal('0')
            code=request.form.get('offer_code','').strip().upper()
            if code:
                offer=query('''SELECT * FROM offers WHERE code=%s AND active=1
                               AND start_date<=%s AND end_date>=%s''',(code,ci,ci),one=True)
                if offer:
                    discount=(subtotal*Decimal(str(offer['discount_percent']))/Decimal('100')).quantize(Decimal('0.01'))
                else:
                    flash('Invalid or expired offer code.','warning')
            taxable,tax,total,advance,balance=pricing(subtotal,discount)
            booking_id=execute('''INSERT INTO bookings
                (user_id,room_id,check_in,check_out,guests,subtotal,discount,total_amount,
                 advance_amount,balance_amount,advance_paid,balance_paid,status)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0,0,'Pending')''',
                (session['user_id'],available[0]['id'],ci,co,guests,subtotal,discount,total,advance,balance))

            execute('''INSERT INTO payments(booking_id,method,gateway,status,amount)
                       VALUES(%s,'Razorpay','Razorpay','Pending',%s)''',(booking_id,advance))

            if razorpay and RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET:
                client=razorpay.Client(auth=(RAZORPAY_KEY_ID,RAZORPAY_KEY_SECRET))
                order=client.order.create(data={
                    'amount':int(advance*100),'currency':'INR',
                    'receipt':f'HB-{booking_id}',
                    'notes':{'booking_id':str(booking_id),'payment_stage':'advance_50_percent'}
                })
                execute('UPDATE payments SET gateway="Razorpay", razorpay_order_id=%s WHERE booking_id=%s',
                        (order['id'],booking_id))
                return render_template('payment.html', booking_id=booking_id, room=room,
                    subtotal=subtotal, discount=discount, tax=tax, total=total,
                    advance=advance, balance=balance, order=order, key_id=RAZORPAY_KEY_ID,
                    user=query('SELECT * FROM users WHERE id=%s',(session['user_id'],),one=True))
            flash('Booking created as pending. Add Razorpay Test/Live keys to collect the required 50% advance online.','warning')
            return redirect(url_for('confirmation',booking_id=booking_id))
        except (ValueError, Error) as e:
            flash('Please enter valid booking details.','danger')
    return render_template('booking.html', room=room, today=date.today().isoformat(),
                           tax_rate=TAX_RATE, advance_rate=ADVANCE_RATE)

@app.route('/payment/verify', methods=['POST'])
@login_required
def verify_payment():
    data=request.get_json() or request.form
    try:
        booking_id=int(data['booking_id'])
    except Exception:
        return jsonify({'ok':False,'message':'Invalid booking.'}),400
    b=query('SELECT * FROM bookings WHERE id=%s AND user_id=%s',(booking_id,session['user_id']),one=True)
    p=query('SELECT * FROM payments WHERE booking_id=%s ORDER BY id DESC LIMIT 1',(booking_id,),one=True)
    if not b or not p or not RAZORPAY_KEY_SECRET:
        return jsonify({'ok':False,'message':'Payment configuration missing.'}),400
    try:
        client=razorpay.Client(auth=(RAZORPAY_KEY_ID,RAZORPAY_KEY_SECRET))
        client.utility.verify_payment_signature({
            'razorpay_order_id':data['razorpay_order_id'],
            'razorpay_payment_id':data['razorpay_payment_id'],
            'razorpay_signature':data['razorpay_signature']
        })
        execute('''UPDATE payments SET status="Paid", razorpay_payment_id=%s,
                   razorpay_signature=%s, paid_at=NOW() WHERE id=%s''',
                (data['razorpay_payment_id'],data['razorpay_signature'],p['id']))
        execute('''UPDATE bookings SET status="Confirmed",advance_paid=advance_amount,
                   balance_paid=0 WHERE id=%s''',(booking_id,))
        add_notification(session['user_id'],'Booking confirmed',
                         f'Booking #{booking_id} is confirmed. 50% advance received; the remaining 50% is due on arrival.',
                         booking_id)
        return jsonify({'ok':True,'redirect':url_for('confirmation',booking_id=booking_id)})
    except Exception:
        execute('UPDATE payments SET status="Failed" WHERE id=%s',(p['id'],))
        return jsonify({'ok':False,'message':'Payment verification failed.'}),400

@app.route('/confirmation/<int:booking_id>')
@login_required
def confirmation(booking_id):
    b=query('''SELECT b.*, rt.name room_type, r.room_number, p.status payment_status, p.method,
               p.razorpay_payment_id
               FROM bookings b JOIN rooms r ON r.id=b.room_id JOIN room_types rt ON rt.id=r.room_type_id
               LEFT JOIN payments p ON p.booking_id=b.id
               WHERE b.id=%s AND b.user_id=%s ORDER BY p.id DESC LIMIT 1''',
            (booking_id,session['user_id']),one=True)
    return render_template('confirmation.html', booking=b)

@app.route('/my-bookings')
@login_required
def my_bookings():
    rows=query('''SELECT b.*,rt.name room_type,r.room_number,p.status payment_status,
                  p.method,p.paid_at FROM bookings b
                  JOIN rooms r ON r.id=b.room_id JOIN room_types rt ON rt.id=r.room_type_id
                  LEFT JOIN payments p ON p.booking_id=b.id
                  WHERE b.user_id=%s ORDER BY b.created_at DESC''',(session['user_id'],))
    notifications=query('SELECT * FROM notifications WHERE user_id=%s ORDER BY created_at DESC LIMIT 10',
                        (session['user_id'],))
    return render_template('my_bookings.html', bookings=rows, notifications=notifications)

@app.route('/booking/<int:booking_id>/modify', methods=['GET','POST'])
@login_required
def modify_booking(booking_id):
    b=query('''SELECT b.*,rt.name room_type,rt.price,rt.capacity,r.room_number
               FROM bookings b JOIN rooms r ON r.id=b.room_id JOIN room_types rt ON rt.id=r.room_type_id
               WHERE b.id=%s AND b.user_id=%s''',(booking_id,session['user_id']),one=True)
    if not b or b['status'] in ('Cancelled','Rejected','Checked-out','Checked-in'):
        flash('This booking can no longer be modified.','warning'); return redirect(url_for('my_bookings'))
    if request.method=='POST':
        try:
            ci=datetime.strptime(request.form['check_in'],'%Y-%m-%d').date()
            co=datetime.strptime(request.form['check_out'],'%Y-%m-%d').date()
            guests=int(request.form['guests'])
            if ci < date.today() or co<=ci or guests<1 or guests>b['capacity']: raise ValueError
            room_meta=query('SELECT room_type_id FROM rooms WHERE id=%s',(b['room_id'],),one=True)
            available=available_rooms(room_meta['room_type_id'],ci,co,exclude_booking=booking_id)
            if not available:
                flash('The room is unavailable for the new dates.','danger'); return redirect(request.url)
            subtotal=money(Decimal(str(b['price']))*nights_between(ci,co))
            _,tax,total,advance,balance=pricing(subtotal,Decimal(str(b['discount'] or 0)))
            paid=money(b['advance_paid'])
            if total > money(b['total_amount']) and paid < advance:
                # Additional advance is required; keep booking pending until it is paid.
                execute('''UPDATE bookings SET check_in=%s,check_out=%s,guests=%s,subtotal=%s,
                           total_amount=%s,advance_amount=%s,balance_amount=%s,status='Pending' WHERE id=%s''',
                        (ci,co,guests,subtotal,total,advance,balance,booking_id))
                flash('Dates updated. An additional advance payment is required before the booking is reconfirmed.','warning')
            else:
                execute('''UPDATE bookings SET check_in=%s,check_out=%s,guests=%s,subtotal=%s,
                           total_amount=%s,advance_amount=%s,balance_amount=%s WHERE id=%s''',
                        (ci,co,guests,subtotal,total,advance,balance,booking_id))
                flash('Booking details updated.','success')
            return redirect(url_for('my_bookings'))
        except (ValueError, Error):
            flash('Please enter valid dates and guest count.','danger')
    return render_template('modify_booking.html', booking=b, today=date.today().isoformat())

@app.route('/booking/<int:booking_id>/cancel', methods=['POST'])
@login_required
def cancel_booking(booking_id):
    b=query('''SELECT b.*,p.status payment_status FROM bookings b
               LEFT JOIN payments p ON p.booking_id=b.id WHERE b.id=%s AND b.user_id=%s
               ORDER BY p.id DESC LIMIT 1''',(booking_id,session['user_id']),one=True)
    if not b:
        flash('Booking not found.','danger'); return redirect(url_for('my_bookings'))
    if b['status'] in ('Cancelled','Checked-out','Rejected','Checked-in'):
        flash('This booking cannot be cancelled now.','warning'); return redirect(url_for('my_bookings'))
    total=money(b['total_amount'])
    paid=money(b['advance_paid'])
    fee=(total*CANCELLATION_RATE/Decimal('100')).quantize(Decimal('0.01')) if paid>0 else Decimal('0')
    refund=max(paid-fee,Decimal('0.00'))
    execute('''UPDATE bookings SET status='Cancelled',cancelled_at=NOW(),
               cancellation_fee=%s,refund_amount=%s WHERE id=%s''',(fee,refund,booking_id))
    if paid>0 and refund>0 and RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET:
        paid_row=query('''SELECT razorpay_payment_id FROM payments
                          WHERE booking_id=%s AND status='Paid'
                          AND razorpay_payment_id IS NOT NULL ORDER BY id DESC LIMIT 1''',(booking_id,),one=True)
        if paid_row and paid_row.get('razorpay_payment_id'):
            try:
                client=razorpay.Client(auth=(RAZORPAY_KEY_ID,RAZORPAY_KEY_SECRET))
                client.payment.refund(paid_row['razorpay_payment_id'], {'amount': int(refund*100)})
                execute('''UPDATE payments SET status='Refunded' WHERE booking_id=%s
                           AND razorpay_payment_id=%s''',(booking_id,paid_row['razorpay_payment_id']))
            except Exception:
                # Keep the refund amount recorded as "due" for admin follow-up.
                pass
    add_notification(session['user_id'],'Booking cancelled',
                     f'Booking #{booking_id} cancelled. Cancellation charge: ₹{fee:.2f}. Refund due: ₹{refund:.2f}.',
                     booking_id,'cancellation')
    flash(f'Booking cancelled. 10% cancellation charge: ₹{fee:.2f}. Refund due: ₹{refund:.2f}.','success')
    return redirect(url_for('my_bookings'))

@app.route('/notifications/read', methods=['POST'])
@login_required
def notifications_read():
    execute('UPDATE notifications SET read_at=NOW() WHERE user_id=%s AND read_at IS NULL',(session['user_id'],))
    return redirect(url_for('my_bookings'))

@app.route('/receipt/<int:booking_id>')
@login_required
def receipt(booking_id):
    b=query('''SELECT b.*,u.name,u.email,u.phone,rt.name room_type,rt.bed_type,r.room_number,
               p.status payment_status,p.method,p.razorpay_payment_id
               FROM bookings b JOIN users u ON u.id=b.user_id JOIN rooms r ON r.id=b.room_id
               JOIN room_types rt ON rt.id=r.room_type_id LEFT JOIN payments p ON p.booking_id=b.id
               WHERE b.id=%s AND b.user_id=%s ORDER BY p.id DESC LIMIT 1''',
            (booking_id,session['user_id']),one=True)
    return render_template('receipt.html', booking=b)

@app.route('/receipt/<int:booking_id>/download')
@login_required
def receipt_pdf(booking_id):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    b=query('''SELECT b.*,u.name,u.email,u.phone,rt.name room_type,r.room_number,
               p.status payment_status,p.method,p.razorpay_payment_id
               FROM bookings b JOIN users u ON u.id=b.user_id JOIN rooms r ON r.id=b.room_id
               JOIN room_types rt ON rt.id=r.room_type_id LEFT JOIN payments p ON p.booking_id=b.id
               WHERE b.id=%s AND b.user_id=%s ORDER BY p.id DESC LIMIT 1''',
            (booking_id,session['user_id']),one=True)
    if not b: return 'Not found',404
    buf=io.BytesIO(); c=canvas.Canvas(buf,pagesize=A4); y=800
    c.setFont('Helvetica-Bold',20); c.drawString(50,y,'HOTEL BOOKING RECEIPT'); y-=45
    c.setFont('Helvetica',11)
    lines=[
        f"Booking ID: #{b['id']}",f"Guest: {b['name']}",f"Email: {b['email']}",f"Phone: {b['phone']}",
        f"Room: {b['room_type']} (Room {b['room_number']})",f"Check-in: {b['check_in']}",
        f"Check-out: {b['check_out']}",f"Guests: {b['guests']}",f"Subtotal: Rs. {b['subtotal']}",
        f"Discount: Rs. {b['discount']}",f"GST/Taxes: Rs. {money(b['total_amount'])-money(b['subtotal'])+money(b['discount'])}",
        f"Total: Rs. {b['total_amount']}",f"50% Advance: Rs. {b['advance_amount']}",
        f"Advance Paid: Rs. {b['advance_paid']}",f"Balance Due on Arrival: Rs. {b['balance_amount']-b['balance_paid']}",
        f"Payment: {b['payment_status']} via {b['method']}",
        f"Cancellation Fee: Rs. {b['cancellation_fee']}",f"Refund Due: Rs. {b['refund_amount']}"
    ]
    for line in lines:
        c.drawString(50,y,line); y-=22
    c.drawString(50,y,'Thank you for choosing our hotel.'); c.save(); buf.seek(0)
    return send_file(buf,as_attachment=True,download_name=f'booking_receipt_{booking_id}.pdf',mimetype='application/pdf')

@app.route('/reviews', methods=['GET','POST'])
@login_required
def reviews():
    if request.method=='POST':
        booking_id=int(request.form['booking_id']); b=query('SELECT * FROM bookings WHERE id=%s AND user_id=%s AND status="Checked-out"',(booking_id,session['user_id']),one=True)
        if b: execute('INSERT INTO reviews(booking_id,user_id,rating,review) VALUES(%s,%s,%s,%s)',(booking_id,session['user_id'],int(request.form['rating']),request.form['review'])); flash('Review submitted.','success')
    done=query('SELECT id FROM bookings WHERE user_id=%s AND status="Checked-out" AND id NOT IN (SELECT booking_id FROM reviews)',(session['user_id'],))
    all_reviews=query('SELECT rv.*,u.name FROM reviews rv JOIN users u ON u.id=rv.user_id ORDER BY rv.created_at DESC')
    return render_template('reviews.html', eligible=done, reviews=all_reviews)


@app.route('/admin')
@admin_required
def admin_dashboard():
    stats={
        'total_rooms':query('SELECT COUNT(*) c FROM rooms',one=True)['c'],
        'total_bookings':query('SELECT COUNT(*) c FROM bookings',one=True)['c'],
        'today_checkins':query('SELECT COUNT(*) c FROM bookings WHERE check_in=CURDATE() AND status NOT IN ("Cancelled","Rejected")',one=True)['c'],
        'today_checkouts':query('SELECT COUNT(*) c FROM bookings WHERE check_out=CURDATE() AND status NOT IN ("Cancelled","Rejected")',one=True)['c'],
        'available_rooms':query('''SELECT COUNT(*) c FROM rooms r WHERE r.status='Available' AND r.id NOT IN (SELECT b.room_id FROM bookings b WHERE b.status NOT IN ('Cancelled','Rejected') AND CURDATE() BETWEEN b.check_in AND DATE_SUB(b.check_out,INTERVAL 1 DAY))''',one=True)['c'],
        'occupied_rooms':query('''SELECT COUNT(DISTINCT r.id) c FROM rooms r JOIN bookings b ON b.room_id=r.id WHERE b.status IN ('Confirmed','Checked-in') AND CURDATE() BETWEEN b.check_in AND DATE_SUB(b.check_out,INTERVAL 1 DAY)''',one=True)['c'],
        'revenue':query('SELECT COALESCE(SUM(amount),0) total FROM payments WHERE status="Paid"',one=True)['total']
    }
    return render_template('admin/dashboard.html',stats=stats)


@app.route('/admin/bookings')
@admin_required
def admin_bookings():
    rows=query('''SELECT b.*,u.name,u.email,rt.name room_type,r.room_number,
                  p.status payment_status,p.method,p.paid_at
                  FROM bookings b JOIN users u ON u.id=b.user_id
                  JOIN rooms r ON r.id=b.room_id JOIN room_types rt ON rt.id=r.room_type_id
                  LEFT JOIN payments p ON p.booking_id=b.id
                  ORDER BY b.created_at DESC''')
    return render_template('admin/bookings.html',bookings=rows)

@app.route('/admin/bookings/<int:booking_id>/status', methods=['POST'])
@admin_required
def admin_booking_status(booking_id):
    status=request.form['status']
    b=query('SELECT * FROM bookings WHERE id=%s',(booking_id,),one=True)
    if not b: return redirect(url_for('admin_bookings'))
    if status in ('Confirmed','Checked-in') and money(b['advance_paid']) < money(b['advance_amount']):
        flash('The 50% advance must be paid before a booking can be confirmed or checked in.','danger')
        return redirect(url_for('admin_bookings'))
    execute('UPDATE bookings SET status=%s WHERE id=%s',(status,booking_id))
    if status in ('Confirmed','Checked-in','Checked-out','Rejected','Cancelled'):
        add_notification(b['user_id'],f'Booking #{booking_id} updated',
                         f'Your booking status is now {status}.',booking_id,'status')
    flash('Booking status updated.','success')
    return redirect(url_for('admin_bookings'))

@app.route('/admin/bookings/<int:booking_id>/balance', methods=['POST'])
@admin_required
def admin_balance_paid(booking_id):
    b=query('SELECT * FROM bookings WHERE id=%s',(booking_id,),one=True)
    if not b: return redirect(url_for('admin_bookings'))
    balance=max(money(b['balance_amount'])-money(b['balance_paid']),Decimal('0'))
    if balance>0:
        execute('UPDATE bookings SET balance_paid=balance_amount WHERE id=%s',(booking_id,))
        execute('''INSERT INTO payments(booking_id,method,gateway,status,amount,paid_at)
                   VALUES(%s,'Pay at Hotel','Manual','Paid',%s,NOW())''',(booking_id,balance))
        add_notification(b['user_id'],'Balance payment received',
                         f'The remaining 50% balance of ₹{balance:.2f} for booking #{booking_id} has been marked paid.',
                         booking_id,'payment')
        flash('Remaining balance marked as paid.','success')
    else:
        flash('No balance is currently due.','info')
    return redirect(url_for('admin_bookings'))

@app.route('/admin/bookings/<int:booking_id>/delete', methods=['POST'])
@admin_required
def admin_delete_booking(booking_id):
    b=query('SELECT id,status FROM bookings WHERE id=%s',(booking_id,),one=True)
    if not b: return redirect(url_for('admin_bookings'))
    if b['status'] not in ('Rejected','Cancelled','Checked-out'):
        flash('Only rejected, cancelled or completed (checked-out) bookings can be deleted.','danger')
        return redirect(url_for('admin_bookings'))
    execute('DELETE FROM bookings WHERE id=%s',(booking_id,))
    flash(f'Booking #{booking_id} removed from the admin booking list.','success')
    return redirect(url_for('admin_bookings'))

@app.route('/admin/rooms', methods=['GET','POST'])
@admin_required
def admin_rooms():
    if request.method=='POST':
        rt=int(request.form['room_type_id']); num=request.form['room_number']; execute('INSERT INTO rooms(room_type_id,room_number,status) VALUES(%s,%s,"Available")',(rt,num)); flash('Room added.','success')
    return render_template('admin/rooms.html',rooms=query('SELECT r.*,rt.name room_type FROM rooms r JOIN room_types rt ON rt.id=r.room_type_id ORDER BY r.room_number'),types=query('SELECT * FROM room_types ORDER BY name'))


@app.route('/admin/rooms/<int:room_id>/status', methods=['POST'])
@admin_required
def admin_room_status(room_id):
    status=request.form['status']
    if status not in ('Available','Occupied','Maintenance'): abort(400)
    execute('UPDATE rooms SET status=%s WHERE id=%s',(status,room_id))
    flash('Room status updated.','success'); return redirect(url_for('admin_rooms'))

@app.route('/admin/rooms/<int:room_id>/delete', methods=['POST'])
@admin_required
def admin_delete_room(room_id):
    b=query('SELECT id FROM bookings WHERE room_id=%s AND status NOT IN ("Cancelled","Rejected","Checked-out") LIMIT 1',(room_id,),one=True)
    if b:
        flash('This room has an active booking and cannot be deleted.','danger')
    else:
        execute('DELETE FROM rooms WHERE id=%s',(room_id,))
        flash('Room removed.','success')
    return redirect(url_for('admin_rooms'))

@app.route('/admin/gallery', methods=['GET','POST'])
@admin_required
def admin_gallery():
    if request.method=='POST':
        execute('INSERT INTO gallery_images(category,title,image_url,featured) VALUES(%s,%s,%s,%s)',(request.form['category'],request.form['title'],request.form['image_url'],1 if request.form.get('featured') else 0)); flash('Gallery image added.','success')
    return render_template('admin/gallery.html',images=query('SELECT * FROM gallery_images ORDER BY id DESC'))


@app.route('/admin/offers', methods=['GET','POST'])
@admin_required
def admin_offers():
    if request.method=='POST':
        execute('INSERT INTO offers(title,description,code,discount_percent,start_date,end_date,active) VALUES(%s,%s,%s,%s,%s,%s,1)',(request.form['title'],request.form['description'],request.form['code'].upper(),request.form['discount_percent'],request.form['start_date'],request.form['end_date'])); flash('Offer added.','success')
    return render_template('admin/offers.html',offers=query('SELECT * FROM offers ORDER BY id DESC'))


@app.route('/admin/offers/<int:offer_id>/delete', methods=['POST'])
@admin_required
def admin_delete_offer(offer_id):
    execute('DELETE FROM offers WHERE id=%s',(offer_id,)); flash('Offer deleted.','success'); return redirect(url_for('admin_offers'))

@app.route('/admin/gallery/<int:image_id>/delete', methods=['POST'])
@admin_required
def admin_delete_gallery(image_id):
    execute('DELETE FROM gallery_images WHERE id=%s',(image_id,)); flash('Gallery image deleted.','success'); return redirect(url_for('admin_gallery'))

@app.route('/admin/reviews/<int:review_id>/toggle', methods=['POST'])
@admin_required
def admin_toggle_review(review_id):
    execute('UPDATE reviews SET visible=1-visible WHERE id=%s',(review_id,)); flash('Review visibility updated.','success'); return redirect(url_for('admin_reviews'))

@app.route('/admin/reviews')
@admin_required
def admin_reviews(): return render_template('admin/reviews.html',reviews=query('SELECT rv.*,u.name FROM reviews rv JOIN users u ON u.id=rv.user_id ORDER BY rv.created_at DESC'))


@app.route('/admin/customers')
@admin_required
def admin_customers(): return render_template('admin/customers.html',customers=query('SELECT id,name,email,phone,created_at FROM users WHERE role="customer" ORDER BY created_at DESC'))


@app.route('/admin/payments')
@admin_required
def admin_payments(): return render_template('admin/payments.html',payments=query('''SELECT p.*,b.id booking_id,u.name FROM payments p JOIN bookings b ON b.id=p.booking_id JOIN users u ON u.id=b.user_id ORDER BY p.created_at DESC'''))


@app.route('/admin/reports')
@admin_required
def admin_reports():
    daily=query('SELECT DATE(created_at) day,COUNT(*) bookings FROM bookings GROUP BY DATE(created_at) ORDER BY day DESC LIMIT 30')
    monthly=query('SELECT DATE_FORMAT(created_at,"%Y-%m") month,COUNT(*) bookings FROM bookings GROUP BY DATE_FORMAT(created_at,"%Y-%m") ORDER BY month DESC LIMIT 12')
    revenue=query('SELECT COALESCE(SUM(amount),0) revenue FROM payments WHERE status="Paid"',one=True)['revenue']
    most=query('''SELECT rt.name,COUNT(*) bookings FROM bookings b JOIN rooms r ON r.id=b.room_id JOIN room_types rt ON rt.id=r.room_type_id WHERE b.status NOT IN ('Cancelled','Rejected') GROUP BY rt.id ORDER BY bookings DESC LIMIT 1''',one=True)
    occupancy=query('''SELECT ROUND(100*SUM(CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END)/NULLIF(COUNT(r.id),0),2) occupancy FROM rooms r LEFT JOIN bookings b ON b.room_id=r.id AND b.status NOT IN ('Cancelled','Rejected') AND CURDATE() BETWEEN b.check_in AND DATE_SUB(b.check_out,INTERVAL 1 DAY)''',one=True)['occupancy']
    cancelled=query('SELECT COUNT(*) c FROM bookings WHERE status="Cancelled"',one=True)['c']
    return render_template('admin/reports.html',daily=daily,monthly=monthly,revenue=revenue,most=most,occupancy=occupancy,cancelled=cancelled)


@app.route('/admin/settings', methods=['GET','POST'])
@admin_required
def admin_settings():
    if request.method=='POST':
        fields=['name','tagline','about','address','phone','email','map_embed_url','hero_image_url']
        vals=[request.form.get(f,'') for f in fields]
        execute('UPDATE hotel_info SET name=%s,tagline=%s,about=%s,address=%s,phone=%s,email=%s,map_embed_url=%s,hero_image_url=%s WHERE id=1',vals); flash('Hotel settings updated.','success')
    return render_template('admin/settings.html',hotel=query('SELECT * FROM hotel_info WHERE id=1',one=True))


@app.errorhandler(404)
def not_found(e):
    return render_template('error.html', message='Page not found.', detail='The page you requested does not exist.'),404

@app.errorhandler(Error)
def mysql_error(e):
    return render_template('error.html', message='MySQL connection/database error. Check README setup steps.', detail=str(e)),500


if __name__ == '__main__':
    app.run(debug=False)
