from django.urls import path

from routing import views

urlpatterns = [
    path("api/route/", views.route_plan, name="route-plan"),
    path("api/route/map/", views.route_map, name="route-map"),
    path("api/health/", views.health, name="health"),
]
