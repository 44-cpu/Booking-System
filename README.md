# Raasta Booking System

Raasta Booking System is a coach booking web application. Passengers can browse routes and
trips, check seat availability, view the coach layout, and book, view, edit,
or cancel bookings. Staff endpoints support a booking manifest and moving a
booking to another seat.

## Tech stack

- Python and Django
- Django REST Framework
- PostgreSQL
- Built frontend served from `dist/` by Django

## Project structure

- `config/` - Django project settings and URL routing
- `tickets/` - booking models, API views, admin, migrations, and management
  commands for demo data
- `dist/` - built frontend served at the site root, with assets under
  `/assets/`
- `manage.py` - Django management entry point

## Setup

1. Create and activate a virtual environment.
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and fill in your own values.
4. Create the PostgreSQL database named in your `.env`.
5. Run migrations:

   ```bash
   python manage.py migrate
   ```

6. Optionally load demo data:

   ```bash
   python manage.py seed_demo
   python manage.py seed_calendar
   ```

7. Start the development server:

   ```bash
   python manage.py runserver
   ```

Then open http://127.0.0.1:8000/ in your browser.
