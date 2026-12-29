from django.db import models as m
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.contrib.postgres.constraints import ExclusionConstraint
from django.utils import timezone
from datetime import timedelta


def fk(model):
    return m.ForeignKey(model, on_delete=m.PROTECT)


class City(m.Model):
    name = m.CharField(max_length=64, unique=True)
    code = m.CharField(max_length=5)

    def __str__(self):
        return self.name


class Route(m.Model):
    name = m.CharField(max_length=120, unique=True)
    active = m.BooleanField(default=True)

    def __str__(self):
        return self.name


def validate_route(stops):
    if len(stops) < 2 or [s.order for s in stops] != list(range(1, len(stops) + 1)):
        raise ValidationError("Use consecutive stops starting at 1, at least two.")
    if (
        stops[0].offset
        or stops[-1].fare
        or any(a.offset >= b.offset or not a.fare for a, b in zip(stops, stops[1:]))
    ):
        raise ValidationError(
            "Start at minute zero, increase times, and set positive fares except zero on the last stop."
        )


class RouteStop(m.Model):
    route = m.ForeignKey(Route, on_delete=m.CASCADE)
    city = fk(City)
    order = m.PositiveIntegerField()
    fare = m.PositiveIntegerField(help_text="PKR to next stop")
    offset = m.PositiveIntegerField(help_text="Minutes after departure")

    class Meta:
        ordering = ["order"]
        unique_together = [("route", "order"), ("route", "city")]

    def __str__(self):
        return str(self.city)


class Bus(m.Model):
    registration = m.CharField(max_length=30, unique=True)
    name = m.CharField(max_length=80)
    category = m.CharField(max_length=40, default="Business class")
    layout = m.CharField(max_length=40, default="2+1")

    def __str__(self):
        return self.registration

    def generate(self, rows):
        if self.seat_set.exists() or self.trip_set.exists():
            raise ValidationError("Use a new bus.")
        Seat.objects.bulk_create(
            [
                Seat(
                    bus=self,
                    number=i + 1,
                    row=i // 3 + 1,
                    position=["Left window", "Aisle", "Solo window"][i % 3],
                )
                for i in range(rows * 3)
            ]
        )


class Seat(m.Model):
    bus = m.ForeignKey(Bus, on_delete=m.CASCADE)
    number = m.PositiveIntegerField()
    row = m.PositiveIntegerField()
    position = m.CharField(max_length=40)

    class Meta:
        ordering = ["number"]
        unique_together = [("bus", "number"), ("bus", "row", "position")]

    def __str__(self):
        return f"{self.bus} · {self.number:02}"


class CoachMedia(m.Model):
    bus = fk(Bus)
    revision = m.SlugField()
    photos = m.JSONField(default=list)
    scan = m.JSONField(default=dict)
    captured = m.DateField()
    rights = m.JSONField()
    verified = m.BooleanField(default=False)

    class Meta:
        unique_together = [("bus", "revision")]


class SeatView(m.Model):
    media = fk(CoachMedia)
    seat = fk(Seat)
    pose = m.JSONField()
    source = m.CharField(max_length=20)
    panorama = m.TextField(blank=True)
    preview = m.TextField(blank=True)
    photo = m.TextField(blank=True)

    class Meta:
        unique_together = [("media", "seat")]

    def clean(self):
        if self.media.bus_id != self.seat.bus_id:
            raise ValidationError("Wrong coach.")


class Trip(m.Model):
    route = fk(Route)
    bus = fk(Bus)
    departure = m.DateTimeField(db_index=True)
    status = m.CharField(
        max_length=12,
        choices=[("OPEN", "Scheduled"), ("CLOSED", "Closed")],
        default="OPEN",
    )

    class Meta:
        unique_together = [("bus", "departure")]

    def __str__(self):
        return f"{self.bus} {timezone.localtime(self.departure):%d %b %H:%M}"

    def time(self, stop):
        return timezone.localtime(self.departure) + timedelta(minutes=stop.offset)

    def allowed(self, stop):
        return (
            self.status == "OPEN"
            and self.route.active
            and self.time(stop) > timezone.now()
        )

    def clean(self):
        if self.route_id:
            validate_route(list(self.route.routestop_set.all()))
        if self.bus_id and not self.bus.seat_set.exists():
            raise ValidationError("Add seats first.")


class Passenger(m.Model):
    owner = fk(User)
    name = m.CharField(max_length=100)
    phone = m.CharField(max_length=13)


class Booking(m.Model):
    reference = m.CharField(max_length=20, unique=True)
    owner = fk(User)
    passenger = fk(Passenger)
    trip = fk(Trip)
    seat = fk(Seat)
    boarding = fk(RouteStop)
    destination = m.ForeignKey(RouteStop, on_delete=m.PROTECT, related_name="arrivals")
    start_order = m.IntegerField()
    end_order = m.IntegerField()
    discount = m.PositiveIntegerField(default=0)
    fare = m.PositiveIntegerField()
    status = m.CharField(
        max_length=12,
        choices=[("CONFIRMED", "Confirmed"), ("CANCELLED", "Cancelled")],
        default="CONFIRMED",
    )
    created = m.DateTimeField(auto_now_add=True)
    cancelled = m.DateTimeField(null=True)

    class Meta:
        constraints = [
            m.CheckConstraint(
                condition=m.Q(start_order__gte=1, start_order__lt=m.F("end_order")),
                name="valid_interval",
            ),
            ExclusionConstraint(
                name="no_seat_overlap",
                expressions=[
                    ("trip", "="),
                    ("seat", "="),
                    (m.Func("start_order", "end_order", function="int4range"), "&&"),
                ],
                condition=m.Q(status="CONFIRMED"),
            ),
        ]
