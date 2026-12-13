from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

admin.site.site_header = "Administration ComptaSc"
admin.site.site_title = "ComptaSc"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("connexion/", auth_views.LoginView.as_view(), name="login"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("pieces.urls")),
]
# Les fichiers des pièces ne sont jamais servis en accès public : voir la vue fichier_piece.
