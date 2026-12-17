# Hotel Booking System — Professional College Project Upgrade

This project keeps the original **dark background + gold hotel style** while upgrading the customer and admin workflows.

## Core booking/payment policy
- **50% advance at booking** — paid through Razorpay when configured.
- **50% balance on arrival** — admin can mark the arrival balance as paid.
- **Cancellation charge: 10% of the booking total** for a paid booking.
- The system records the **cancellation fee and refund due**. An actual gateway refund must be completed by the administrator/payment provider before it is treated as processed.
- Booking status is only changed to **Confirmed after successful server-side verification of the advance payment**.
- Tax rate is configurable through `.env` (`TAX_RATE=5.00` by default for this college-project demo; change it to the rate applicable to your actual hotel/tariff).

## Included customer features
- Professional responsive dark/gold UI preserving the original visual identity.
- Hotel homepage with hero, facilities, rooms, gallery, offers, reviews, map and contact information.
- Room categories with photos, descriptions, capacity, bed type and amenities.
- Date/guest availability search.
- Coupon/offer codes.
- Secure Razorpay Checkout for the 50% advance.
- Transparent total / advance / arrival-balance breakdown.
- Booking confirmation.
- My Bookings dashboard.
- Booking modification before check-in (with additional advance handling when required).
- Booking cancellation with 10% cancellation charge calculation and refund-due display.
- Booking receipts and downloadable PDF receipts.
- Guest reviews after checkout.
- In-app booking/payment/status notifications.
- Profile management.
- Responsive mobile layout.
- User passwords stored as hashes.

## Included admin features
- Dashboard with room, booking, check-in/out and revenue statistics.
- Booking lifecycle: Pending → Confirmed → Checked-in → Checked-out.
- Reject/cancel bookings.
- Mark the remaining 50% arrival balance as paid.
- Delete rejected, cancelled and completed bookings.
- Room inventory add/status/delete.
- Customer list.
- Payment records.
- Offers management with delete.
- Gallery management with delete.
- Review visibility controls.
- Revenue, booking, occupancy and cancellation reports.
- Hotel settings.
- Protected admin routes.

## Security / production-minded improvements
- Password hashing with Werkzeug.
- Session cookie hardening.
- CSRF protection for POST actions.
- Server-side Razorpay signature verification.
- Input/date/guest validation.
- Custom 404 page.
- Database foreign keys and cascading cleanup where appropriate.

## Important deployment notes
This remains a college/local Flask project. Before a real public deployment, configure:
1. A strong random `SECRET_KEY`.
2. Correct MySQL credentials.
3. Razorpay Test Mode keys for demonstration; Live Mode only for an actual merchant account.
4. Correct hotel name/contact/map/photo information.
5. A legally applicable tax rate.
6. HTTPS and secure cookies.
7. A real email/notification provider if email/SMS/WhatsApp notifications are required.

## Admin demo account
- Email: `admin@hotel.local`
- Password: `admin123`

Change this before any real deployment.

## Setup in Windows CMD

```cmd
cd C:\Users\shahn\Downloads\Hotel_Booking_System_V2\Hotel_Booking_System_V2
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Import the database:

```cmd
"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe" -u root -p < database.sql
```

Create `.env` from `.env.example`, enter your MySQL password and Razorpay Test Mode keys, then:

```cmd
python app.py
```

Open:

```text
http://127.0.0.1:5000
```

## Project structure
- `app.py` — Flask routes, booking/payment logic and admin operations
- `database.sql` — MySQL schema and seed data
- `templates/` — customer/admin pages
- `static/css/style.css` — dark/gold professional styling
- `static/js/app.js` — browser-side behavior
- `.env.example` — configuration template
- `requirements.txt` — Python dependencies
