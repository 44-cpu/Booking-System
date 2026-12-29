from django.contrib import admin
from django.forms.models import BaseInlineFormSet
from .models import *

admin.site.site_header = "Raasta · Operations"


class Ordered(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if self.instance.pk and self.instance.trip_set.exists():
            return
        if not any(self.errors):
            validate_route(
                sorted(
                    [
                        f.instance
                        for f in self.forms
                        if f.cleaned_data and not f.cleaned_data.get("DELETE")
                    ],
                    key=lambda x: x.order,
                )
            )


class Frozen(admin.TabularInline):
    extra = 0

    def locked(self, obj):
        return obj and (
            obj.trip_set.exists()
            or (isinstance(obj, Bus) and obj.coachmedia_set.exists())
        )

    def has_change_permission(self, r, obj=None):
        return not self.locked(obj) and super().has_change_permission(r, obj)

    def has_delete_permission(self, r, obj=None):
        return not self.locked(obj) and super().has_delete_permission(r, obj)

    def has_add_permission(self, r, obj=None):
        return not self.locked(obj) and super().has_add_permission(r, obj)


class Stops(Frozen):
    model = RouteStop
    formset = Ordered


class Seats(Frozen):
    model = Seat


@admin.register(City)
class Cities(admin.ModelAdmin):
    search_fields = ["name"]

    def get_readonly_fields(self, r, obj=None):
        return (
            ["name", "code"]
            if obj and obj.routestop_set.filter(route__trip__isnull=False).exists()
            else []
        )


@admin.register(Route)
class Routes(admin.ModelAdmin):
    inlines = [Stops]
    list_display = ["name", "active"]
    search_fields = ["name"]
    actions = ["clone"]

    @admin.action(description="Clone with editable stops")
    def clone(self, r, qs):
        for route in qs:
            copy = Route.objects.create(
                name=route.name[:95] + " copy " + str(Route.objects.count())
            )
            for s in route.routestop_set.all():
                s.pk = None
                s.route = copy
                s.save()


@admin.register(Bus)
class Fleet(admin.ModelAdmin):
    inlines = [Seats]
    list_display = ["registration", "name", "category", "capacity"]
    search_fields = ["name", "registration"]
    actions = ["generate"]

    def capacity(self, b):
        return b.seat_set.count()

    def get_readonly_fields(self, r, obj=None):
        return (
            ["layout", "registration", "category"]
            if obj and (obj.trip_set.exists() or obj.coachmedia_set.exists())
            else []
        )

    @admin.action(description="Generate 30 seats on empty 2+1 buses")
    def generate(self, r, qs):
        for b in qs.filter(
            layout="2+1", seat__isnull=True, trip__isnull=True
        ).distinct():
            b.generate(10)


@admin.register(Trip)
class Schedule(admin.ModelAdmin):
    list_display = ["bus", "route", "departure", "status"]
    list_filter = ["status", "route", "departure"]
    search_fields = ["bus__registration"]

    def get_readonly_fields(self, r, obj=None):
        return ["route", "bus", "departure"] if obj and obj.booking_set.exists() else []


@admin.register(Booking)
class Ledger(admin.ModelAdmin):
    list_display = [
        "reference",
        "trip",
        "seat",
        "boarding",
        "destination",
        "fare",
        "status",
    ]
    list_filter = ["status", "trip"]
    search_fields = ["reference", "passenger__name"]

    def has_add_permission(self, r):
        return False

    def has_change_permission(self, r, obj=None):
        return False

    def has_delete_permission(self, r, obj=None):
        return False
