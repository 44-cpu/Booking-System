import re, secrets
from django.conf import settings
from .calendar_demo import schedule
from datetime import date
from django.db import transaction, IntegrityError
from django.contrib.auth import login, logout, authenticate
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, IsAdminUser
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError as Bad
from .models import *


def integer(x):
    if not re.fullmatch("[1-9][0-9]{0,8}", str(x)):
        raise Bad("Invalid identifier.")
    return int(x)


def filtered(q, params):
    if params.get("date"):
        try:
            q = q.filter(departure__date=date.fromisoformat(params["date"]))
        except ValueError:
            raise Bad("Use YYYY-MM-DD.")
    for key in ["route", "trip"]:
        if params.get(key):
            q = q.filter(
                **{("pk" if key == "trip" else "route_id"): integer(params[key])}
            )
    return q.select_related("bus", "route").order_by("departure")


def stops(t):
    return list(t.route.routestop_set.select_related("city"))


def trip(pk):
    return get_object_or_404(Trip.objects.select_related("bus", "route"), pk=pk)


@api_view(["POST"])
@csrf_protect
def calendar(r):
    try:
        day = date.fromisoformat(r.data.get("date", ""))
    except (ValueError, TypeError):
        raise Bad("Choose a valid date.")
    if not 0 <= (day - timezone.localdate()).days <= 1826:
        raise Bad("Choose today or a date within five years.")
    if settings.DEMO_CALENDAR:
        schedule(day)
    return Response(list_trips({"date": day.isoformat()}))


@api_view()
def trips(r):
    return Response(list_trips(r.GET))


def list_trips(params):
    return [
        dict(
            id=t.pk,
            bus=str(t.bus),
            name=t.bus.name,
            category=t.bus.category,
            route=t.route.name,
            routeId=t.route_id,
            stops=[
                dict(
                    id=s.pk,
                    name=s.city.name,
                    code=s.city.code,
                    time=t.time(s).isoformat(),
                    fare=s.fare,
                )
                for s in route
            ],
        )
        for t in filtered(
            Trip.objects.filter(status="OPEN", route__active=True), params
        )
        for route in [stops(t)]
        if len(route) >= 2 and t.time(route[-2]) > timezone.now()
    ]


def journey(t, p):
    route = stops(t)
    by_id = {s.pk: s for s in route}
    a, b = [by_id.get(integer(p.get(k))) for k in ["from_stop", "to_stop"]]
    if not a or not b or a.order >= b.order:
        raise Bad("Choose downstream stops on this route.")
    legs = route[a.order - 1 : b.order - 1]
    return route, a, b, sum(s.fare for s in legs)


def confirmed(t):
    return Booking.objects.filter(trip=t, status="CONFIRMED")


def overlaps(t, a, b):
    return confirmed(t).filter(start_order__lt=b.order, end_order__gt=a.order)


@api_view()
def availability(r, pk):
    t = trip(pk)
    route, a, b, fare = journey(t, r.GET)
    busy = list(confirmed(t).values_list("seat_id", "start_order", "end_order"))
    seats = [
        dict(
            id=s.pk,
            number=s.number,
            row=s.row,
            position=s.position,
            available=not any(
                i == s.pk and x < b.order and y > a.order for i, x, y in busy
            ),
            legs=[
                any(i == s.pk and x <= stop.order < y for i, x, y in busy)
                for stop in route[:-1]
            ],
        )
        for s in t.bus.seat_set.all()
    ]
    return Response(
        dict(
            seats=seats,
            fare=fare,
            count=sum(s["available"] for s in seats),
            open=t.allowed(a),
            breakdown=[
                dict(start=str(s), end=str(route[s.order]), fare=s.fare)
                for s in route[a.order - 1 : b.order - 1]
            ],
        )
    )


@api_view()
def coach(r, pk, seat=None):
    bus = trip(pk).bus
    media = bus.coachmedia_set.filter(verified=True).last()
    views = (
        {
            v.seat_id: dict(
                source=v.source,
                pose=v.pose,
                photo=v.photo,
                preview=v.preview,
                panorama=v.panorama,
            )
            for v in media.seatview_set.filter(seat__bus=bus)
        }
        if media
        else {}
    )
    if seat:
        get_object_or_404(bus.seat_set, pk=seat)
        return Response(views.get(seat, dict(source="unavailable")))
    counts = {
        k: sum(v["source"] == k for v in views.values())
        for k in ["panorama", "scan", "photo"]
    }
    counts["unavailable"] = bus.seat_set.count() - sum(counts.values())
    return Response(
        dict(
            bus=str(bus),
            revision=media.revision if media else None,
            photos=media.photos if media else [],
            scan=media.scan if media else {},
            views=views,
            coverage=counts,
        )
    )


@api_view(["GET", "POST", "DELETE"])
@ensure_csrf_cookie
@csrf_protect
def session(r):
    if r.method == "POST":
        if settings.LIVE_DEMO and r.data == {"guest": True}:
            user = User(username="guest-" + secrets.token_hex(12))
            user.set_unusable_password()
            user.save()
        else:
            user = authenticate(
                username=r.data.get("username"), password=r.data.get("password")
            )
        if not user:
            raise Bad("Check username and password.")
        login(r, user)
    if r.method == "DELETE":
        logout(r)
    return Response(
        dict(
            name=r.user.get_username(),
            staff=r.user.is_staff,
            live=settings.LIVE_DEMO,
            today=timezone.localdate(),
            tomorrow=timezone.localdate() + timedelta(days=1),
            last=timezone.localdate() + timedelta(days=1826),
        )
    )


def details(data):
    name = data.get("name", "")
    phone = re.sub(r"[\s()-]", "", str(data.get("phone", "")))
    if not isinstance(name, str) or not 2 <= len(name.strip()) <= 100:
        raise Bad("Enter a passenger name.")
    if not re.fullmatch(r"(?:0|\+92)3[0-9]{9}", phone):
        raise Bad("Use 03XX XXXXXXX or +923XX XXXXXXX.")
    return dict(name=name.strip(), phone="+92" + phone[-10:])


def receipt(b):
    return dict(
        reference=b.reference,
        passenger=b.passenger_id,
        name=b.passenger.name,
        phone=b.passenger.phone,
        bus=str(b.trip.bus),
        seat=b.seat.number,
        start=str(b.boarding),
        end=str(b.destination),
        time=b.trip.time(b.boarding).isoformat(),
        fare=b.fare,
        discount=b.discount,
        status=b.status,
        canCancel=b.status == "CONFIRMED" and b.trip.allowed(b.boarding),
    )


def conflict():
    return Response(
        dict(
            code="SEAT_CONFLICT",
            detail="That seat was just booked. Choose another seat.",
        ),
        409,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def book(r):
    p = r.data
    promo = p.get("promo", "")
    if promo not in ("", "RAASTA10"):
        raise Bad("Invalid promo code.")
    if set(p) - {"promo"} != {"trip", "seat", "from_stop", "to_stop", "name", "phone"}:
        raise Bad("Unexpected or missing fields.")
    try:
        with transaction.atomic():
            t = trip(integer(p["trip"]))
            _, a, b, price = journey(t, p)
            s = t.bus.seat_set.filter(pk=integer(p["seat"])).first()
            if not s or not t.allowed(a):
                raise Bad("Invalid seat or boarding closed.")
            if overlaps(t, a, b).filter(seat=s).exists():
                return conflict()
            person = Passenger.objects.create(owner=r.user, **details(p))
            ticket = Booking.objects.create(
                reference="RA-" + secrets.token_hex(5).upper(),
                owner=r.user,
                passenger=person,
                trip=t,
                seat=s,
                boarding=a,
                destination=b,
                start_order=a.order,
                end_order=b.order,
                fare=price - (price // 10 if promo else 0),
                discount=price // 10 if promo else 0,
            )
    except IntegrityError as e:
        if (
            getattr(getattr(e.__cause__, "diag", None), "constraint_name", None)
            == "no_seat_overlap"
        ):
            return conflict()
        raise
    return Response(receipt(ticket), 201)


def owned(q, user):
    return q if user.is_staff else q.filter(owner=user)


@api_view()
@permission_classes([IsAuthenticated])
def mine(r):
    return Response(
        [
            receipt(b)
            for b in r.user.booking_set.order_by("-created").select_related(
                "passenger",
                "seat",
                "boarding__city",
                "destination__city",
                "trip__route",
                "trip__bus",
            )
        ]
    )


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def edit(r, pk):
    p = get_object_or_404(owned(Passenger.objects, r.user), pk=pk)
    if set(r.data) - {"name", "phone"}:
        raise Bad("Only name and phone are editable.")
    values = details(
        dict(name=r.data.get("name", p.name), phone=r.data.get("phone", p.phone))
    )
    p.name, p.phone = values.values()
    p.save()
    return Response(values)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def cancel(r, ref):
    b = get_object_or_404(
        owned(Booking.objects.select_for_update(), r.user), reference=ref
    )
    if b.status == "CONFIRMED":
        if not b.trip.allowed(b.boarding):
            raise Bad("Boarding closed.")
        b.status = "CANCELLED"
        b.cancelled = timezone.now()
        b.save()
    return Response(receipt(b))


@api_view()
@permission_classes([IsAdminUser])
def report(r, kind):
    rows = []
    totals = {}
    from django.db.models import Prefetch

    trips = filtered(Trip.objects.all(), r.GET).prefetch_related(
        "route__routestop_set__city",
        "bus__seat_set",
        Prefetch(
            "booking_set",
            queryset=Booking.objects.filter(status="CONFIRMED").only(
                "start_order", "end_order", "trip_id", "seat_id", "fare"
            ),
            to_attr="sales",
        ),
    )
    for t in trips:
        route = list(t.route.routestop_set.all())
        cap = t.bus.seat_set.count()
        sales = t.sales
        key = t.route.name
        totals[key] = totals.get(key, 0) + sum(b.fare for b in sales)
        for a, b in zip(route, route[1:]):
            n = len(
                {x.seat_id for x in sales if x.start_order <= a.order < x.end_order}
            )
            rows.append(
                dict(
                    trip=str(t),
                    leg=f"{a} → {b}",
                    count=n,
                    capacity=cap,
                    percent=round(100 * n / cap, 1),
                )
            )
    return Response(totals if kind == "revenue" else rows)


@api_view()
@permission_classes([IsAdminUser])
def manifest(r):
    """Staff-only snapshot. Keep passenger details out of public seat availability."""
    trips = list(filtered(Trip.objects.all(), {}))
    choices = [
        dict(
            id=t.pk,
            label=f"{t.bus} · {t.route} · {t.departure.astimezone(timezone.get_current_timezone()):%d %b %Y, %H:%M}",
        )
        for t in trips
    ]
    if not trips:
        return Response({"trips": []})
    t = trip(integer(r.GET.get("trip", trips[0].pk)))
    sales = t.booking_set.select_related(
        "seat", "passenger", "boarding__city", "destination__city"
    ).order_by("seat__number", "-created")
    return Response(
        dict(
            trips=choices,
            trip=t.pk,
            bus=str(t.bus),
            stops=[
                dict(name=str(s), code=s.city.code, order=s.order) for s in stops(t)
            ],
            seats=list(t.bus.seat_set.values("id", "number", "row", "position")),
            tickets=[
                dict(
                    **receipt(b),
                    seatId=b.seat_id,
                    first=b.start_order,
                    last=b.end_order,
                )
                for b in sales
            ],
        ),
        headers={"Cache-Control": "private, no-store"},
    )


@api_view(["POST"])
@permission_classes([IsAdminUser])
def move_seat(r, ref):
    if set(r.data) != {"seat", "previous"}:
        raise Bad("Specify current and destination seat IDs.")
    try:
        with transaction.atomic():
            booking = get_object_or_404(
                Booking.objects.select_for_update(), reference=ref
            )
            if booking.status != "CONFIRMED" or not booking.trip.allowed(
                booking.boarding
            ):
                raise Bad("Only active bookings before boarding may be moved.")
            if booking.seat_id != integer(r.data["previous"]):
                return Response(
                    {
                        "detail": "Another staff member changed this booking. Review the current seat."
                    },
                    409,
                )
            seat = booking.trip.bus.seat_set.filter(pk=integer(r.data["seat"])).first()
            if not seat or seat.pk == booking.seat_id:
                raise Bad("Choose another seat on this coach.")
            if (
                overlaps(booking.trip, booking.boarding, booking.destination)
                .filter(seat=seat)
                .exists()
            ):
                return conflict()
            booking.seat = seat
            booking.save(update_fields=["seat"])
            return Response(receipt(booking))
    except IntegrityError as exc:
        if (
            getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
            == "no_seat_overlap"
        ):
            return conflict()
        raise
