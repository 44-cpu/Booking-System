from django.core.management.base import BaseCommand
from django.conf import settings
from datetime import datetime, time
from tickets.models import *
from django.db import transaction


class Command(BaseCommand):
    @transaction.atomic
    def handle(self, **opts):
        for name in ["demo", "staffdemo", "fixture"]:
            u, new = User.objects.get_or_create(username=name)
            if new:
                u.is_staff = u.is_superuser = name == "staffdemo"
                if name == "fixture" or settings.LIVE_DEMO:
                    u.is_staff = u.is_superuser = False
                    u.set_unusable_password()
                else:
                    u.set_password("Raasta123!")
                u.save()
        route, new = Route.objects.get_or_create(name="Bahawalpur – Lahore")
        if new:
            for i, (city, code, fare, offset) in enumerate(
                [
                    ("Bahawalpur", "BWP", 600, 0),
                    ("Multan", "MUX", 1200, 90),
                    ("Sahiwal", "SWL", 900, 240),
                    ("Lahore", "LHR", 0, 390),
                ],
                1,
            ):
                c, _ = City.objects.get_or_create(name=city, defaults={"code": code})
                RouteStop.objects.create(
                    route=route, city=c, order=i, fare=fare, offset=offset
                )
        stops = list(route.routestop_set.all())
        for n in (1, 2):
            bus, new = Bus.objects.get_or_create(
                registration=f"FM-0{n}", defaults={"name": "Faisal Movers"}
            )
            if new:
                bus.generate(10)
            dt = timezone.make_aware(
                datetime.combine(
                    timezone.localdate() + timedelta(days=1), time(6 + 3 * n)
                )
            )
            t, new = Trip.objects.get_or_create(
                bus=bus, departure=dt, defaults={"route": route}
            )
            if n == 1 and new:
                for seat, a, b in [
                    (12, 1, 2),
                    (2, 1, 4),
                    (6, 1, 4),
                    (10, 2, 3),
                    (17, 2, 3),
                    (21, 3, 4),
                    (28, 3, 4),
                ]:
                    p = Passenger.objects.create(
                        owner=u, name=f"Demo Guest {seat}", phone="+923000000000"
                    )
                    Booking.objects.create(
                        reference=f"S-{t.pk}-{seat}",
                        owner=u,
                        passenger=p,
                        trip=t,
                        seat=bus.seat_set.get(number=seat),
                        boarding=stops[a - 1],
                        destination=stops[b - 1],
                        start_order=a,
                        end_order=b,
                        fare=sum(x.fare for x in stops[a - 1 : b - 1]),
                    )
            self.stdout.write(str(t))
