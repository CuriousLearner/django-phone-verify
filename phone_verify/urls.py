# Third Party Stuff
from rest_framework.routers import SimpleRouter

# phone_verify
from .api import VerificationViewSet

# SimpleRouter adds the two actions and nothing else. DefaultRouter also adds an API root view
# at the mount point, which hides the root view of a project router mounted on the same prefix.
default_router = SimpleRouter(trailing_slash=False)
default_router.register("phone", VerificationViewSet, basename="phone")

urlpatterns = list(default_router.urls)
