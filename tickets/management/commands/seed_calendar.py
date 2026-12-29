from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from tickets.calendar_demo import schedule


class Command(BaseCommand):
    help = "Add one week of fictional trips on the existing demo route"

    def handle(self, **opts):
        for i in range(8):
            schedule(timezone.localdate() + timedelta(days=i))
