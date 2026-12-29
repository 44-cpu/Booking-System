from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
from tickets import views as v

urlpatterns = (
    [
        path("api/staff/manifest/", v.manifest),
        path("api/staff/bookings/<str:ref>/move/", v.move_seat),
        path("admin/", admin.site.urls),
        path("api/session/", v.session),
        path("api/calendar/", v.calendar),
        path("api/trips/", v.trips),
        path("api/trips/<int:pk>/availability/", v.availability),
        path("api/trips/<int:pk>/coach/", v.coach),
        path("api/trips/<int:pk>/seats/<int:seat>/view/", v.coach),
        path("api/bookings/", v.book),
        path("api/bookings/mine/", v.mine),
        path("api/passengers/<int:pk>/", v.edit),
        path("api/bookings/<str:ref>/cancel/", v.cancel),
        path("api/reports/<str:kind>/", v.report),
        path(
            "",
            serve,
            {"document_root": settings.BASE_DIR / "dist", "path": "index.html"},
        ),
    ]
    + static("/assets/", document_root=settings.BASE_DIR / "dist/assets")
    + static("/media/", document_root=settings.MEDIA_ROOT)
)
