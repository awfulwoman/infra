# Runs inside the Healthchecks container through `manage.py shell`.
# Makes the first account, sets its password and gives its project the API
# key that the Ansible roles use. Safe to run on every deploy: it prints
# CHANGED with the names of what it touched, or UNCHANGED.
#
# Secrets arrive in the environment, never on a command line:
#   HC_ADMIN_EMAIL, HC_ADMIN_PASSWORD, HC_API_KEY (starts with hcw_)
import hmac
import os

from django.conf import settings
from django.contrib.auth.models import User

from hc.accounts.models import Project
from hc.accounts.views import _make_user
from hc.api.models import Check

PROJECT_NAME = os.environ.get("HC_PROJECT_NAME", "infra")

email = os.environ["HC_ADMIN_EMAIL"].strip().lower()
password = os.environ["HC_ADMIN_PASSWORD"]
api_key = os.environ["HC_API_KEY"]

# The key is stored as its first 8 secret characters plus an HMAC, so it has
# to look like the keys Healthchecks makes itself.
if not api_key.startswith("hcw_") or len(api_key) < 20:
    raise SystemExit("HC_API_KEY must start with hcw_ and have at least 16 more characters")
if "-" in api_key[4:] or "_" in api_key[4:]:
    raise SystemExit("HC_API_KEY must use letters and digits only after hcw_")
if not password.strip():
    raise SystemExit("HC_ADMIN_PASSWORD must not be blank")

changed = []

user = User.objects.filter(email=email).first()
if user is None:
    # Also makes the profile, the first project and an email integration
    # for this address, which is the one "channels: *" hands to every check.
    user = _make_user(email)
    changed.append("user")

if not (user.is_staff and user.is_superuser and user.check_password(password)):
    user.set_password(password)
    user.is_staff = True
    user.is_superuser = True
    user.save()
    changed.append("password")

project = Project.objects.filter(owner=user).order_by("id").first()
if project is None:
    raise SystemExit("The account has no project")

if project.name != PROJECT_NAME:
    project.name = PROJECT_NAME
    project.save()
    changed.append("project name")

secret = api_key[4:]
digest = hmac.digest(settings.SECRET_KEY.encode(), api_key.encode(), "sha256")
wanted = secret[:8] + "." + digest.hex()
if project.api_key != wanted:
    project.api_key = wanted
    project.save()
    changed.append("api key")

# The sample check that comes with a new account would sit "new" forever.
removed, _ = Check.objects.filter(project=project, name="My First Check", n_pings=0).delete()
if removed:
    changed.append("sample check")

print("CHANGED: " + ", ".join(changed) if changed else "UNCHANGED")
