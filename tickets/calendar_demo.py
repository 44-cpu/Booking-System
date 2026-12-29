"""Materialize fictional departures once. Never refill a cancelled seat."""

from datetime import datetime, time
from random import Random
from django.db import transaction
from django.utils import timezone
from .models import Booking, Bus, Passenger, Route, Trip, User


@transaction.atomic
def schedule(day):
    route = Route.objects.filter(name="Bahawalpur – Lahore", active=True).first()
    owner = User.objects.filter(username="fixture").first()
    if not route or not owner:
        return
    stops = list(route.routestop_set.all())
    if len(stops) != 4:
        return
    for bus in Bus.objects.filter(registration__in=["FM-01", "FM-02"]):
        dt = timezone.make_aware(
            datetime.combine(day, time(9 if bus.registration == "FM-01" else 12))
        )
        if dt + timezone.timedelta(minutes=stops[-2].offset) <= timezone.now():
            continue
        t, created = Trip.objects.get_or_create(
            bus=bus, departure=dt, defaults={"route": route}
        )
        if not created:
            continue
        rng = Random(f"{day}-{bus.registration}")
        seats = list(bus.seat_set.all())
        for seat in rng.sample(seats, min(len(seats), rng.randint(5, 11))):
            a, b = rng.choice([(0, 3), (1, 3), (0, 2), (1, 2), (2, 3)])
            p = Passenger.objects.create(
                owner=owner, name=f"Demo Guest {seat.number:02}", phone="+923000000000"
            )
            Booking.objects.create(
                reference=f"S-{t.pk}-{seat.number}",
                owner=owner,
                passenger=p,
                trip=t,
                seat=seat,
                boarding=stops[a],
                destination=stops[b],
                start_order=a + 1,
                end_order=b + 1,
                fare=sum(s.fare for s in stops[a:b]),
            )
