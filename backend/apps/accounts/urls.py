from django.urls import path

from .views import auth, users

urlpatterns = [
    path("auth/csrf/", auth.CsrfView.as_view()),
    path("auth/login/", auth.LoginView.as_view()),
    path("auth/logout/", auth.LogoutView.as_view()),
    path("auth/me/", auth.MeView.as_view()),
    path("auth/password-reset/", auth.PasswordResetView.as_view()),
    path("auth/password-reset/confirm/", auth.PasswordResetConfirmView.as_view()),
    path("admin/users/", users.UserList.as_view()),
    path("admin/users/<uuid:pk>/", users.UserDetail.as_view()),
    path("admin/roles/", users.RoleList.as_view()),
]
